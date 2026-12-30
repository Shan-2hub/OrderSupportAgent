from __future__ import annotations

import json
import os
import time
from typing import Any

from .rubric import RubricEngine
from order_support_agent.observability import JsonlTracer
from order_support_agent.config import _load_dotenv
from order_support_agent.guardrails import exponential_backoff_retry, is_transient_provider_error


class PanelError(RuntimeError):
    pass


def _parse_panel(text: str, expected_ids: set[str]) -> list[dict[str, Any]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PanelError("model panel returned invalid JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("scores"), list):
        raise PanelError("model panel response must contain a scores array")
    results = []
    for item in data["scores"]:
        if not isinstance(item, dict) or item.get("id") not in expected_ids:
            continue
        ratio = item.get("ratio")
        if isinstance(ratio, bool) or not isinstance(ratio, (float, int)) or not 0 <= ratio <= 1:
            continue
        results.append({"id": item["id"], "ratio": float(ratio),
                        "evidence": [str(x)[:200] for x in item.get("evidence", [])[:5]],
                        "remediation": str(item.get("remediation", "Review this criterion.") )[:500]})
    if {r["id"] for r in results} != expected_ids:
        raise PanelError("model panel omitted one or more rubric criteria")
    return results


def _check_panel_budget(payload: dict[str, Any], max_tokens: int = 12000) -> None:
    estimated = (len(json.dumps(payload, ensure_ascii=True)) + 3) // 4
    if estimated > max_tokens:
        raise PanelError(f"assessment panel input budget exceeded: {estimated}>{max_tokens}")


def _openai_grade(payload: dict[str, Any]) -> list[dict[str, Any]]:
    from openai import OpenAI
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=25, max_retries=0)
    response = client.chat.completions.create(
        model=os.getenv("ASSESSOR_OPENAI_MODEL") or os.getenv("OPENAI_MODEL", "gpt-6-luna"),
        messages=[{"role": "system", "content": "You are a strict software assessment grader. Score only the supplied evidence. Return a JSON object with scores: one item per criterion, fields id, ratio (0..1), evidence (array), remediation (string). Never infer missing evidence."},
                  {"role": "user", "content": json.dumps(payload, sort_keys=True)}],
        response_format={"type": "json_object"}, max_completion_tokens=3000,
    )
    return _parse_panel(response.choices[0].message.content or "", set(payload["criterion_ids"]))


def _anthropic_grade(payload: dict[str, Any]) -> list[dict[str, Any]]:
    import anthropic
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], timeout=25, max_retries=0)
    response = client.messages.create(
        model=os.getenv("ASSESSOR_ANTHROPIC_MODEL", "claude-sonnet-5-6"),
        max_tokens=2500,
        system="You are an independent strict software assessment grader. Score only supplied evidence. Return JSON with scores array; each item has id, ratio from 0 to 1, evidence array, remediation. Never infer missing evidence.",
        messages=[{"role": "user", "content": json.dumps(payload, sort_keys=True)}],
    )
    text = "".join(block.text for block in response.content if getattr(block, "type", None) == "text")
    return _parse_panel(text, set(payload["criterion_ids"]))


class MultiModelPanel:
    def __init__(self, rubric: RubricEngine, disagreement_threshold: float = 0.20,
                 tracer: JsonlTracer | None = None) -> None:
        self.rubric = rubric
        self.disagreement_threshold = disagreement_threshold
        self.tracer = tracer or JsonlTracer("traces/assessment-panel.jsonl")

    def grade(self, evidence: dict[str, Any], require_dual: bool = False) -> dict[str, Any]:
        # The assessor runs outside the candidate sandbox, so load the operator's
        # local .env here. The sandbox itself never receives provider credentials.
        _load_dotenv()
        criteria = self.rubric.rubric["criteria"]
        baseline = self.rubric.heuristic_scores(evidence)
        ids = {c["id"] for c in criteria}
        payload = {"criterion_ids": sorted(ids), "rubric": criteria,
                   "evidence": evidence, "instruction": "Use only facts in evidence. Missing evidence must receive a low score."}
        openai_available = bool(os.getenv("OPENAI_API_KEY"))
        anthropic_available = bool(os.getenv("ANTHROPIC_API_KEY"))
        if require_dual and not (openai_available and anthropic_available):
            self.tracer.emit("panel_configuration_error", reason="dual_vendor_keys_missing")
            raise PanelError("dual-model grading requires OPENAI_API_KEY and ANTHROPIC_API_KEY")

        estimated_input_tokens = (len(json.dumps(payload, ensure_ascii=True)) + 3) // 4
        try:
            _check_panel_budget(payload)
        except PanelError:
            self.tracer.emit("panel_budget_rejected", estimated_input_tokens=estimated_input_tokens, limit=12000)
            raise
        vendor_scores: dict[str, list[dict[str, Any]]] = {}
        errors: dict[str, str] = {}
        provider_metrics: dict[str, dict[str, Any]] = {}
        if openai_available:
            started = time.perf_counter()
            model = os.getenv("ASSESSOR_OPENAI_MODEL") or os.getenv("OPENAI_MODEL", "gpt-6-luna")
            self.tracer.emit("panel_provider_started", provider="openai", model=model,
                             estimated_input_tokens=estimated_input_tokens)
            try:
                max_attempts = max(1, int(os.getenv("MAX_RETRIES", "1")) + 1)
                vendor_scores["openai"] = exponential_backoff_retry(
                    lambda: _openai_grade(payload),
                    max_attempts=max_attempts,
                    base_delay_seconds=0.25,
                    tracer=self.tracer,
                    request_id="assessment_panel",
                    operation_name="openai_assessment_grade",
                    retryable=is_transient_provider_error,
                )
                provider_metrics["openai"] = {"model": model, "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                                               "estimated_input_tokens": estimated_input_tokens,
                                               "criteria_returned": len(vendor_scores["openai"])}
                self.tracer.emit("panel_provider_succeeded", provider="openai", **provider_metrics["openai"])
            except Exception as exc:
                errors["openai"] = type(exc).__name__
                self.tracer.emit("panel_provider_failed", provider="openai", model=model,
                                 error_type=type(exc).__name__,
                                 latency_ms=round((time.perf_counter() - started) * 1000, 2))
        if anthropic_available:
            started = time.perf_counter()
            model = os.getenv("ASSESSOR_ANTHROPIC_MODEL", "claude-sonnet-5-6")
            self.tracer.emit("panel_provider_started", provider="anthropic", model=model,
                             estimated_input_tokens=estimated_input_tokens)
            try:
                max_attempts = max(1, int(os.getenv("MAX_RETRIES", "1")) + 1)
                vendor_scores["anthropic"] = exponential_backoff_retry(
                    lambda: _anthropic_grade(payload),
                    max_attempts=max_attempts,
                    base_delay_seconds=0.25,
                    tracer=self.tracer,
                    request_id="assessment_panel",
                    operation_name="anthropic_assessment_grade",
                    retryable=is_transient_provider_error,
                )
                provider_metrics["anthropic"] = {"model": model, "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                                                  "estimated_input_tokens": estimated_input_tokens,
                                                  "criteria_returned": len(vendor_scores["anthropic"])}
                self.tracer.emit("panel_provider_succeeded", provider="anthropic", **provider_metrics["anthropic"])
            except Exception as exc:
                errors["anthropic"] = type(exc).__name__
                self.tracer.emit("panel_provider_failed", provider="anthropic", model=model,
                                 error_type=type(exc).__name__,
                                 latency_ms=round((time.perf_counter() - started) * 1000, 2))

        if require_dual and set(vendor_scores) != {"openai", "anthropic"}:
            failed = sorted({"openai", "anthropic"} - set(vendor_scores))
            detail = ", ".join(f"{name}={errors.get(name, 'not-run')}" for name in failed)
            raise PanelError(f"dual-model grading did not complete successfully: {detail}")

        by_vendor = {name: {row["id"]: row for row in rows} for name, rows in vendor_scores.items()}
        output = []
        # Topic 17 asks for two independent vendors. A single provider plus the
        # deterministic evidence baseline is useful, but is not a complete panel.
        # Require human review whenever fewer than two real vendors succeeded.
        requires_human = len(vendor_scores) < 2
        for criterion, base in zip(criteria, baseline):
            vendor_values = [by_vendor[name][criterion["id"]]["ratio"] for name in by_vendor]
            if len(vendor_values) >= 2:
                disagreement = abs(vendor_values[0] - vendor_values[1])
                if disagreement > self.disagreement_threshold:
                    requires_human = True
                    ratio = min(vendor_values) * 0.5 + sum(vendor_values) / len(vendor_values) * 0.5
                    reconciled = True
                else:
                    ratio = sum(vendor_values) / len(vendor_values)
                    reconciled = False
                source = "openai+anthropic"
            elif len(vendor_values) == 1:
                ratio = (vendor_values[0] + base["ratio"]) / 2
                disagreement = abs(vendor_values[0] - base["ratio"])
                reconciled = disagreement > self.disagreement_threshold
                requires_human = requires_human or reconciled
                source = next(iter(by_vendor)) + "+deterministic"
            else:
                ratio = base["ratio"]
                disagreement = 0.0
                reconciled = False
                source = "offline_deterministic_fallback"
            ratio = round(max(0.0, min(1.0, ratio)), 3)
            model_evidence = []
            remediations = []
            for vendor, rows in by_vendor.items():
                row = rows[criterion["id"]]
                model_evidence.extend([f"{vendor}: {item}" for item in row["evidence"]])
                remediations.append(f"{vendor}: {row['remediation']}")
            output.append({"id": criterion["id"], "name": criterion["name"],
                           "marks_available": criterion["marks"], "ratio": ratio,
                           "score": round(criterion["marks"] * ratio, 2),
                           "evidence": model_evidence or base["evidence"],
                           "remediation": " | ".join(remediations) if remediations else base["remediation"],
                           "panel_source": source, "disagreement": round(disagreement, 3),
                           "reconciled": reconciled})
        total = round(sum(row["score"] for row in output), 2)
        providers_used = sorted(vendor_scores)
        if len(vendor_scores) == 2:
            mode = "multi_vendor"
        elif len(vendor_scores) == 1:
            mode = "single_vendor_plus_deterministic"
        else:
            mode = "offline_deterministic"
        panel_complete = len(vendor_scores) == 2
        self.tracer.emit("panel_grading_completed", providers=providers_used,
                         criteria_count=len(output), total_score=total,
                         panel_complete=panel_complete,
                         human_review_required=requires_human)
        return {"total_score": total, "total_marks": self.rubric.rubric["total_marks"],
                "criteria": output, "provider_metrics": provider_metrics, "providers_used": providers_used,
                "provider_errors": errors, "mode": mode,
                "panel_complete": panel_complete, "expected_vendor_count": 2,
                "human_review_required": requires_human}
