from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from .budget import BudgetGuard
from .observability import JsonlTracer
from .guardrails import exponential_backoff_retry, is_transient_provider_error


class CostLedger:
    def __init__(self, path: str | Path = "traces/cost_ledger.jsonl") -> None:
        self.path = Path(path)

    def record(self, request_id: str, provider: str, model: str, input_tokens: int,
               output_tokens: int, cost_usd: float, status: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        record = {"ts": time.time(), "request_id": request_id, "provider": provider,
                  "model": model, "input_tokens": input_tokens, "output_tokens": output_tokens,
                  "cost_usd": round(cost_usd, 8), "status": status}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, sort_keys=True) + "\n")


class ModelRouter:
    """Optional real-provider wording layer. Business decisions always come from tools/rules."""
    MODEL_RATES = {
        "gpt-4o-mini": (0.10, 0.50),
        "claude-haiku-5-5": (0.10, 0.50),
        "claude-sonnet-5-6": (2.00, 10.00),
        "ollama": (0.0, 0.0),
    }

    def __init__(self, budget: BudgetGuard, tracer: JsonlTracer | None = None,
                 ledger: CostLedger | None = None) -> None:
        self.budget = budget
        self.tracer = tracer or JsonlTracer()
        self.ledger = ledger or CostLedger()

    def _providers(self, complexity: str) -> list[tuple[str, str]]:
        configured = os.getenv("MODEL_ROUTER_MODE", "auto").lower()
        providers: list[tuple[str, str]] = []
        local_enabled = os.getenv("USE_OLLAMA", "false").lower() == "true"
        openai_enabled = bool(os.getenv("OPENAI_API_KEY"))
        anthropic_enabled = bool(os.getenv("ANTHROPIC_API_KEY"))

        if configured == "local":
            return [("ollama", os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct"))] if local_enabled else []
        if configured == "openai":
            return [("openai", os.getenv("OPENAI_MODEL", "gpt-4o-mini"))] if openai_enabled else []
        if configured == "anthropic":
            model = os.getenv("ANTHROPIC_SIMPLE_MODEL" if complexity == "simple" else "ANTHROPIC_COMPLEX_MODEL",
                                  "claude-haiku-5-5" if complexity == "simple" else "claude-sonnet-5-6")
            return [("anthropic", model)] if anthropic_enabled else []

        # Auto policy: small model for simple tasks, general model for complex tasks.
        if complexity == "complex":
            if anthropic_enabled:
                providers.append(("anthropic", os.getenv("ANTHROPIC_COMPLEX_MODEL", "claude-sonnet-5-6")))
            if openai_enabled:
                providers.append(("openai", os.getenv("OPENAI_MODEL", "gpt-4o-mini")))
        else:
            if openai_enabled:
                providers.append(("openai", os.getenv("OPENAI_MODEL", "gpt-4o-mini")))
            if anthropic_enabled:
                providers.append(("anthropic", os.getenv("ANTHROPIC_SIMPLE_MODEL", "claude-haiku-5-5")))
        if local_enabled:
            providers.append(("ollama", os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")))
        return providers

    @staticmethod
    def _call(provider: str, model: str, content: str, timeout: int, system_prompt: str) -> tuple[str, int, int]:
        system = (system_prompt + "\n\nRewrite the support response concisely without changing facts, amounts, status, "
                  "citations, or next steps. Return only the rewritten text. Never add new facts.\n\n" + content)
        if provider in {"openai", "ollama"}:
            from openai import OpenAI
            if provider == "ollama":
                client = OpenAI(base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
                                api_key="ollama", timeout=timeout, max_retries=0)
            else:
                client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=timeout, max_retries=0)
            token_limit = {"max_tokens": 300} if provider == "ollama" else {"max_completion_tokens": 300}
            result = client.chat.completions.create(
                model=model, messages=[{"role": "system", "content": "Preserve facts exactly."},
                                       {"role": "user", "content": system}], **token_limit,
            )
            text = result.choices[0].message.content or ""
            return text, result.usage.prompt_tokens if result.usage else 0, result.usage.completion_tokens if result.usage else 0
        if provider == "anthropic":
            import anthropic
            client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=timeout, max_retries=0)
            result = client.messages.create(model=model, max_tokens=300,
                                            system="Preserve all facts and figures exactly.",
                                            messages=[{"role": "user", "content": system}])
            text = "".join(block.text for block in result.content if getattr(block, "type", None) == "text")
            return text, result.usage.input_tokens, result.usage.output_tokens
        raise ValueError(provider)

    def render(self, request_id: str, deterministic_text: str, complexity: str = "simple",
               system_prompt: str = "You are a careful order-support assistant.") -> dict[str, Any]:
        # Budget the full content sent to the provider, including system instructions,
        # rather than only the deterministic response body.
        rewrite_instruction = ("\n\nRewrite the support response concisely without changing facts, amounts, status, "
                               "citations, or next steps. Return only the rewritten text. Never add new facts.\n\n")
        payload = "Preserve facts exactly.\n" + system_prompt + rewrite_instruction + deterministic_text
        decision = self.budget.check(payload, expected_output_tokens=300)
        if not decision.allowed:
            self.tracer.emit("router_budget_block", request_id=request_id, reason=decision.reason)
            return {"text": deterministic_text, "provider": "deterministic", "fallback": True,
                    "reason": decision.reason}
        providers = self._providers(complexity)
        if not providers:
            self.tracer.emit("router_offline_template", request_id=request_id)
            self.ledger.record(request_id, "deterministic", "rule-template", decision.estimated_tokens,
                               0, 0.0, "offline_no_provider")
            return {"text": deterministic_text, "provider": "deterministic", "fallback": True,
                    "reason": "no_provider_configured"}
        last_error = None
        reserved_cost_usd = 0.0
        for provider, model in providers:
            default_input, default_output = self.MODEL_RATES.get(
                model, (0.0, 0.0) if provider == "ollama" else (None, None)
            )
            model_rate_prefix = f"{provider.upper()}_{model.upper().replace('-', '_')}"
            input_override = (os.getenv(f"{model_rate_prefix}_INPUT_USD_PER_1M")
                              or os.getenv(f"{provider.upper()}_INPUT_USD_PER_1M"))
            output_override = (os.getenv(f"{model_rate_prefix}_OUTPUT_USD_PER_1M")
                               or os.getenv(f"{provider.upper()}_OUTPUT_USD_PER_1M"))
            if default_input is None or default_output is None:
                if not input_override or not output_override:
                    last_error = f"{provider}:missing_cost_rate"
                    self.tracer.emit("router_rate_missing", request_id=request_id, provider=provider, model=model)
                    continue
                default_input, default_output = float(input_override), float(output_override)
            input_rate = float(input_override) if input_override else default_input
            output_rate = float(output_override) if output_override else default_output

            # Reserve a conservative maximum for each provider attempt before sending it.
            # Failed/time-out attempts retain their reservation because the provider may
            # still have processed and billed the request.
            reserved_attempt = (decision.estimated_tokens * input_rate + 300 * output_rate) / 1_000_000
            if reserved_cost_usd + reserved_attempt > self.budget.max_cost_usd:
                self.tracer.emit("router_budget_block", request_id=request_id,
                                 reason="fallback_cost_budget_exhausted",
                                 reserved_cost_usd=round(reserved_cost_usd, 8),
                                 next_attempt_estimate_usd=round(reserved_attempt, 8),
                                 max_request_cost_usd=self.budget.max_cost_usd)
                return {"text": deterministic_text, "provider": "deterministic", "fallback": True,
                        "reason": "per_request_cost_budget_exhausted"}
            reserved_cost_usd += reserved_attempt

            started = time.perf_counter()
            try:
                max_attempts = max(1, int(os.getenv("MAX_RETRIES", "1")) + 1)
                rendered, input_tokens, output_tokens = exponential_backoff_retry(
                    lambda: self._call(
                        provider,
                        model,
                        deterministic_text,
                        int(os.getenv("REQUEST_TIMEOUT_SECONDS", "15")),
                        system_prompt,
                    ),
                    max_attempts=max_attempts,
                    base_delay_seconds=0.25,
                    tracer=self.tracer,
                    request_id=request_id,
                    operation_name=f"{provider}_model_call",
                    retryable=is_transient_provider_error,
                )
                if not rendered.strip():
                    raise ValueError("empty provider response")
                # Guard against new numeric claims in the rewritten text.
                original_digits = sorted(__import__("re").findall(r"\d+(?:\.\d+)?", deterministic_text))
                rewritten_digits = sorted(__import__("re").findall(r"\d+(?:\.\d+)?", rendered))
                if original_digits != rewritten_digits:
                    raise ValueError("provider changed factual figures")
                cost = (input_tokens * input_rate + output_tokens * output_rate) / 1_000_000
                if cost > reserved_attempt:
                    # Do not expose a response whose actual measured cost exceeded the
                    # amount reserved by the request's preflight budget.
                    self.ledger.record(request_id, provider, model, input_tokens, output_tokens, cost, "cost_overrun_quarantined")
                    self.tracer.emit("model_cost_overrun", request_id=request_id, provider=provider,
                                     model=model, cost_usd=round(cost, 8),
                                     reserved_cost_usd=round(reserved_attempt, 8))
                    return {"text": deterministic_text, "provider": "deterministic", "fallback": True,
                            "reason": "provider_cost_exceeded_reserved_request_budget"}
                self.ledger.record(request_id, provider, model, input_tokens, output_tokens, cost, "success")
                self.tracer.emit("model_route_success", request_id=request_id, provider=provider,
                                 model=model, latency_ms=round((time.perf_counter() - started) * 1000, 2),
                                 cost_usd=round(cost, 8))
                return {"text": rendered.strip(), "provider": provider, "model": model, "fallback": False}
            except Exception as exc:
                last_error = f"{provider}:{type(exc).__name__}"
                self.ledger.record(request_id, provider, model, decision.estimated_tokens, 0,
                                   reserved_attempt, "fallback_reserved")
                self.tracer.emit("model_route_fallback", request_id=request_id, provider=provider,
                                 error_type=type(exc).__name__,
                                 reserved_cost_usd=round(reserved_attempt, 8))
        return {"text": deterministic_text, "provider": "deterministic", "fallback": True,
                "reason": last_error or "all_providers_failed"}
