from __future__ import annotations

import hashlib
import re
import uuid
from typing import Any

from .budget import BudgetGuard
from .config import Settings
from .context import ContextPacker, ContextRegion
from .models import CostLedger, ModelRouter
from .observability import JsonlTracer
from .prompting import PromptRegistry, build_user_prompt
from .store import OrderStore
import os
from .tools.registry import ToolError, ToolRegistry
from .validation import FiveLayerValidator


class OrderSupportAgent:
    def __init__(self, store: OrderStore | None = None, settings: Settings | None = None,
                 tracer: JsonlTracer | None = None, router: ModelRouter | None = None) -> None:
        self.settings = settings or Settings.from_env()
        if store is not None:
            self.store = store
        else:
            database_url = os.getenv("DATABASE_URL", "").strip()
            if database_url:
                from .postgres_store import PostgresOrderStore
                self.store = PostgresOrderStore(database_url)
            else:
                self.store = OrderStore()
        if os.getenv("SEED_DEMO_DATA", "true").lower() == "true":
            self.store.seed_demo_data()
        self.tracer = tracer or JsonlTracer()
        self.tools = ToolRegistry(
            self.store,
            self.tracer,
            self.settings.refund_escalation_threshold_usd,
            max_tool_calls=self.settings.max_tool_calls,
        )
        self.budget = BudgetGuard(self.settings.max_request_tokens, self.settings.max_request_cost_usd)
        self.router = router or ModelRouter(self.budget, self.tracer, CostLedger())
        self.prompt_registry = PromptRegistry()
        self.validator = FiveLayerValidator()
        self.context_packer = ContextPacker(max_tokens=2500)

    def handle(self, customer_id: str, message: str, order_id: str | None = None,
               request_id: str | None = None) -> dict[str, Any]:
        request_id = request_id or str(uuid.uuid4())
        self.tools.tool_calls = 0
        request_prompt = {"customer_id": customer_id, "message": message, "order_id": order_id}
        budget_decision = self.budget.check(str(request_prompt), expected_output_tokens=350)
        version, system_prompt = self.prompt_registry.get()
        self.tracer.emit("request_received", request_id=request_id,
                         customer_hash=__import__("hashlib").sha256(customer_id.encode()).hexdigest()[:12],
                         prompt_version=version, estimated_tokens=budget_decision.estimated_tokens)
        if not budget_decision.allowed:
            result = self._response("ESCALATE", "This request is above the automated handling budget, so I have sent it for human review.",
                                    ["budget_guard"], "A support specialist will review your request.")
            return self._finalize(request_id, result, {"action": {}}, False, system_prompt)

        try:
            packed_context = self.context_packer.pack([
                ContextRegion("request_metadata", 100, {"provided_order_id": order_id, "customer_id": customer_id}),
                ContextRegion("support_policy", 90, self.store.get_policy()),
            ])
            built = build_user_prompt(customer_id, message, packed_context)
        except ValueError as exc:
            result = self._response("REFUSE", "I cannot process that message because it did not pass the request checks.", [], "Please rephrase your order-support request.")
            self.tracer.emit("prompt_lint_rejected", request_id=request_id, reason=str(exc))
            return self._finalize(request_id, result, {"action": {}}, True, system_prompt)

        order_match = order_id or self._extract_order_id(message)
        intent = self._classify(message)
        evidence: dict[str, Any] = {"prompt_version": version, "prompt": built["payload"]}
        if intent == "out_of_scope":
            result = self._response("REFUSE", "I can help with orders, shipping, returns, refunds, and support policy, but not with that unrelated request.",
                                    ["support_scope_policy"], "Ask me an order-support question.")
            return self._finalize(request_id, result, evidence, True, system_prompt)

        if intent == "policy":
            policy = self.tools.invoke("get_policy", role="support_agent", actor_id=customer_id)
            evidence["policy"] = policy
            result = self._response("ACCEPT", "Our published policy provides a 30-day refund window. Refunds above $50 require human approval.",
                                    [policy["citation"]], "Share your order ID if you need an order-specific check.")
            return self._finalize(request_id, result, evidence, True, system_prompt)

        if not order_match:
            result = self._response("RETRY", "Please share the order ID (for example, ORD-1001) so I can look up the correct order.",
                                    [], "Provide your order ID.")
            return self._finalize(request_id, result, evidence, True, system_prompt)

        try:
            order = self.tools.invoke("get_order", role="support_agent", actor_id=customer_id,
                                      order_id=order_match, customer_id=customer_id)
        except ToolError:
            order = {"found": False, "order_id": order_match}
        evidence["order"] = order
        evidence["packed_context"] = self.context_packer.pack([
            ContextRegion("verified_order", 100, order),
            ContextRegion("published_policy", 90, self.store.get_policy()),
        ])
        if not order.get("found"):
            result = self._response("ESCALATE", "I could not verify that order under your customer account, so I have not disclosed or changed any order information.",
                                    [f"order_lookup:{order_match}"], "Contact support with your order confirmation.")
            return self._finalize(request_id, result, evidence, True, system_prompt)

        if intent == "refund":
            amount_cents = self._extract_amount_cents(message)
            if amount_cents is None:
                result = self._response("RETRY", "What refund amount are you requesting? I will check it against the verified refundable balance.",
                                        [order["citation"]], "Reply with the amount in USD.")
                return self._finalize(request_id, result, evidence, True, system_prompt)
            threshold = int(round(self.settings.refund_escalation_threshold_usd * 100))
            policy = self.tools.invoke("get_policy", role="support_agent", actor_id=customer_id)
            evidence["policy"] = policy
            if amount_cents > threshold:
                escalation = self.tools.invoke("escalate_case", role="support_agent", actor_id=customer_id,
                                               customer_id=customer_id, order_id=order_match,
                                               reason="refund_above_self_service_threshold",
                                               details={"requested_amount_cents": amount_cents, "threshold_cents": threshold})
                evidence["escalation"] = escalation
                evidence["action"] = {"refund_amount_cents": amount_cents, "refund_issued": False}
                result = self._response("ESCALATE", f"Your requested refund is ${amount_cents / 100:.2f}, which is above the ${self.settings.refund_escalation_threshold_usd:.2f} self-service limit. I have escalated it for human approval; no refund has been issued.",
                                        [order["citation"], "policy:refunds-v1"], f"Your case number is {escalation['case_id']}.")
                return self._finalize(request_id, result, evidence, True, system_prompt)
            if amount_cents > order["refundable_cents"]:
                evidence["action"] = {"refund_amount_cents": amount_cents, "refund_issued": False}
                result = self._response("ESCALATE", "The requested amount is above the remaining refundable balance shown for this order. I have not issued a refund.",
                                        [order["citation"]], "A support specialist can review the order.")
                return self._finalize(request_id, result, evidence, True, system_prompt)
            key = hashlib.sha256(f"{customer_id}|{order_match}|{amount_cents}|{request_id}".encode()).hexdigest()
            try:
                refund = self.tools.invoke("issue_refund", role="support_agent", actor_id=customer_id,
                                           order_id=order_match, customer_id=customer_id,
                                           amount_cents=amount_cents, idempotency_key=key)
            except (ToolError, PermissionError, ValueError):
                escalation = self.tools.invoke("escalate_case", role="support_agent", actor_id=customer_id,
                                               customer_id=customer_id, order_id=order_match,
                                               reason="refund_provider_error",
                                               details={"requested_amount_cents": amount_cents})
                evidence["escalation"] = escalation
                evidence["action"] = {"refund_amount_cents": amount_cents, "refund_issued": False}
                result = self._response("ESCALATE", "The payment provider did not confirm this refund. I have escalated the request for review; no refund has been confirmed.",
                                        [order["citation"], "policy:refunds-v1"],
                                        f"Your case number is {escalation['case_id']}. Do not submit a duplicate request while it is under review.")
                return self._finalize(request_id, result, evidence, True, system_prompt)
            evidence["refund"] = refund
            provider = refund.get("provider", "demo")
            provider_status = refund.get("provider_status")
            refund_issued = provider == "stripe" and provider_status in {"pending", "succeeded", "already_processed"}
            evidence["action"] = {"refund_amount_cents": amount_cents, "refund_issued": refund_issued}
            if provider == "stripe" and (refund.get("requires_manual_reconciliation") or provider_status == "pending_external" or provider_status in {"failed", "canceled", "requires_action"}):
                escalation = self.tools.invoke("escalate_case", role="support_agent", actor_id=customer_id,
                                               customer_id=customer_id, order_id=order_match,
                                               reason="refund_provider_reconciliation",
                                               details={"requested_amount_cents": amount_cents,
                                                        "provider_status": provider_status or "unknown"})
                evidence["escalation"] = escalation
                message = "The payment provider has not confirmed a completed refund. I have escalated this for reconciliation and will not submit a duplicate request."
                result = self._response("ESCALATE", message, [order["citation"], "policy:refunds-v1"],
                                        f"Your case number is {escalation['case_id']}. A specialist will verify the payment status.")
                return self._finalize(request_id, result, evidence, True, system_prompt)
            if refund.get("idempotent"):
                message = (f"This refund request for ${amount_cents / 100:.2f} was already recorded for order {order_match}; no duplicate refund was created.")
            elif provider == "stripe":
                message = f"Your refund request of ${amount_cents / 100:.2f} was submitted for order {order_match}. Provider status: {provider_status}."
            else:
                message = f"A demo refund record of ${amount_cents / 100:.2f} was created for order {order_match}; no money was moved. Set PAYMENT_MODE=stripe with a verified payment intent to submit a real refund."
            result = self._response("ACCEPT", message,
                                    [order["citation"], f"refund:{refund['refund_id']}"], "Please allow the payment provider's normal processing time.")
            return self._finalize(request_id, result, evidence, True, system_prompt)

        status = order["status"]
        total = order["total_cents"] / 100
        result = self._response("ACCEPT", f"Order {order_match} is currently {status}. The recorded order total is ${total:.2f}.",
                                [order["citation"]], "Let me know if you need help with a return or refund.")
        return self._finalize(request_id, result, evidence, True, system_prompt)

    def _finalize(self, request_id: str, response: dict[str, Any], evidence: dict[str, Any],
                  budget_allowed: bool, system_prompt: str) -> dict[str, Any]:
        validated = self.validator.validate(response, evidence, budget_allowed,
                                             int(self.settings.refund_escalation_threshold_usd * 100))
        if validated.decision == "RETRY":
            self.tracer.emit("validation_retry", request_id=request_id, reasons=validated.reasons)
            response = self._response("ESCALATE", "I could not safely validate the response, so I have routed this request to a support specialist.",
                                      response.get("citations", []), "A specialist will review the request.")
            validated = self.validator.validate(response, evidence, budget_allowed,
                                                int(self.settings.refund_escalation_threshold_usd * 100))
        elif validated.decision == "ESCALATE" and response.get("status") != "ESCALATE":
            response = self._response("ESCALATE", "This request needs human review before any action can be taken.",
                                      response.get("citations", []), "A support specialist will review it.")
        complexity = "complex" if response["status"] == "ESCALATE" else "simple"
        rendered = self.router.render(request_id, response["message"], complexity, system_prompt)
        rendered_validation = self.validator.validate({**response, "message": rendered["text"]}, evidence, budget_allowed,
                                                       int(self.settings.refund_escalation_threshold_usd * 100))
        if rendered_validation.decision != "ACCEPT":
            self.tracer.emit("model_output_quarantined", request_id=request_id,
                             reasons=rendered_validation.reasons, provider=rendered["provider"])
            rendered = {"text": response["message"], "provider": "deterministic",
                        "fallback": True, "reason": "post_generation_validation_failed"}
        final = {**response, "message": rendered["text"], "model_provider": rendered["provider"],
                 "model_fallback": rendered["fallback"], "validation": {
                     "decision": validated.decision, "passed_layers": validated.passed_layers,
                     "failed_layers": validated.failed_layers, "reasons": validated.reasons}}
        self.tracer.emit("request_completed", request_id=request_id, status=final["status"],
                         validation=final["validation"], provider=rendered["provider"])
        return final

    @staticmethod
    def _response(status: str, message: str, citations: list[str], next_step: str) -> dict[str, Any]:
        return {"status": status, "message": message, "citations": citations, "next_step": next_step}

    @staticmethod
    def _extract_order_id(message: str) -> str | None:
        match = re.search(r"\bORD-[0-9]{4}\b", message, re.I)
        return match.group(0).upper() if match else None

    @staticmethod
    def _extract_amount_cents(message: str) -> int | None:
        match = re.search(r"\$\s*([0-9]+(?:\.[0-9]{1,2})?)|\b([0-9]+(?:\.[0-9]{1,2})?)\s*(?:USD|dollars?)\b", message, re.I)
        if not match:
            return None
        value = match.group(1) or match.group(2)
        return int(round(float(value) * 100))

    @staticmethod
    def _classify(message: str) -> str:
        text = message.lower()
        if any(x in text for x in ("policy", "refund window", "refund limit", "return window")):
            return "policy"
        if any(x in text for x in ("refund", "money back", "return my payment")):
            return "refund"
        if any(x in text for x in ("order", "shipping", "where is", "delivery", "track")):
            return "order"
        return "out_of_scope"
