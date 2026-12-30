from __future__ import annotations

import hashlib
from typing import Any, Callable

from ..observability import JsonlTracer
from ..store import OrderStore
from ..payment import PaymentError, StripePaymentGateway


class ToolError(RuntimeError):
    pass


class ToolRegistry:
    """Allowlisted tools with role permissions, structured traces and idempotent mutations."""
    def __init__(self, store: OrderStore, tracer: JsonlTracer | None = None,
                 refund_threshold_usd: float = 50.0, max_tool_calls: int = 5) -> None:
        self.store = store
        self.tracer = tracer or JsonlTracer()
        self.refund_threshold_usd = refund_threshold_usd
        self.max_tool_calls = max_tool_calls
        self.tool_calls = 0
        self.permissions = {
            "support_agent": {"get_order", "get_policy", "issue_refund", "escalate_case"},
            "read_only": {"get_order", "get_policy"},
            "supervisor": {"get_order", "get_policy", "issue_refund", "escalate_case"},
        }
        self._tools: dict[str, Callable[..., dict[str, Any]]] = {
            "get_order": self.get_order,
            "get_policy": self.get_policy,
            "issue_refund": self.issue_refund,
            "escalate_case": self.escalate_case,
        }

    def invoke(self, name: str, *, role: str, actor_id: str, **kwargs: Any) -> dict[str, Any]:
        if self.tool_calls >= self.max_tool_calls:
            self.tracer.emit("tool_step_limit_reached", tool=name, role=role,
                             limit=self.max_tool_calls)
            raise ToolError(f"tool step limit reached ({self.max_tool_calls})")
        self.tool_calls += 1
        if role not in self.permissions or name not in self.permissions[role]:
            self.tracer.emit("tool_permission_denied", tool=name, role=role, actor_hash=hashlib.sha256(actor_id.encode()).hexdigest()[:12])
            raise ToolError(f"role {role!r} is not permitted to invoke {name!r}")
        actor_hash = hashlib.sha256(actor_id.encode()).hexdigest()[:12]
        fn = self._tools.get(name)
        if fn is None:
            self.tracer.emit("tool_unknown", tool=name, actor_hash=actor_hash)
            raise ToolError(f"unknown tool: {name}")
        target_customer = kwargs.get("customer_id")
        if name in {"get_order", "issue_refund", "escalate_case"} and target_customer is not None and target_customer != actor_id:
            self.tracer.emit("tool_permission_denied", tool=name, role=role, actor_hash=actor_hash,
                             reason="cross_customer_access_denied")
            raise ToolError("tool actor cannot access or mutate another customer's records")
        try:
            result = fn(actor_id=actor_id, **kwargs)
            self.tracer.emit("tool_invoked", tool=name, role=role, actor_hash=hashlib.sha256(actor_id.encode()).hexdigest()[:12],
                             status="ok", result_summary={k: v for k, v in result.items() if k not in {"customer_id", "payment_intent_id", "provider_refund_id"}})
            return result
        except Exception as exc:
            self.tracer.emit("tool_failed", tool=name, role=role, actor_hash=hashlib.sha256(actor_id.encode()).hexdigest()[:12],
                             error_type=type(exc).__name__, message=str(exc))
            raise

    def get_order(self, order_id: str, customer_id: str, actor_id: str) -> dict[str, Any]:
        order = self.store.get_order(order_id, customer_id)
        if not order:
            return {"found": False, "order_id": order_id, "citation": f"order_lookup:{order_id}"}
        # Payment provider identifiers are server-side only; never place them in prompt context.
        safe_order = {key: value for key, value in order.items() if key != "payment_intent_id"}
        return {"found": True, **safe_order, "citation": f"order_lookup:{order_id}"}

    def get_policy(self, actor_id: str) -> dict[str, Any]:
        policy = self.store.get_policy()
        policy["self_service_refund_limit_usd"] = self.refund_threshold_usd
        return {**policy, "citation": "policy:refunds-v1"}

    def issue_refund(self, order_id: str, customer_id: str, amount_cents: int,
                     idempotency_key: str, actor_id: str) -> dict[str, Any]:
        if not idempotency_key or len(idempotency_key) > 128:
            raise ToolError("a stable idempotency key is required")
        payment_mode = __import__("os").getenv("PAYMENT_MODE", "demo").lower()
        if payment_mode == "stripe":
            verified_order = self.store.get_order(order_id, customer_id)
            if not verified_order:
                raise PermissionError("order not found for this customer")
            if amount_cents <= 0 or amount_cents > verified_order["refundable_cents"]:
                raise ToolError("refund amount is outside the verified refundable balance")
            reservation = self.store.reserve_external_refund(
                order_id, customer_id, amount_cents, idempotency_key
            )
            if reservation.get("idempotent"):
                return reservation
            try:
                gateway_result = StripePaymentGateway().refund(
                    verified_order.get("payment_intent_id"), amount_cents, idempotency_key
                )
            except PaymentError as exc:
                if exc.uncertain:
                    # Keep the balance reserved. The provider may have processed the
                    # idempotent request before a network timeout; manual reconciliation
                    # must happen before another refund attempt is allowed.
                    self.tracer.emit("payment_outcome_uncertain",
                                     refund_id=reservation["refund_id"],
                                     idempotency_hash=hashlib.sha256(idempotency_key.encode()).hexdigest()[:12])
                    return {**reservation, "requires_manual_reconciliation": True}
                self.store.fail_external_refund(idempotency_key)
                raise ToolError("payment provider rejected the refund; no refund was completed") from exc
            except Exception as exc:
                # Unexpected response/transport errors are ambiguous: retain the
                # reservation to prevent a second external refund until reconciled.
                self.tracer.emit("payment_outcome_uncertain",
                                 refund_id=reservation["refund_id"],
                                 idempotency_hash=hashlib.sha256(idempotency_key.encode()).hexdigest()[:12],
                                 error_type=type(exc).__name__)
                return {**reservation, "requires_manual_reconciliation": True}
            return self.store.finalize_external_refund(
                idempotency_key, gateway_result["provider_refund_id"], gateway_result["provider_status"]
            )
        if payment_mode != "demo":
            raise ToolError("PAYMENT_MODE must be demo or stripe")
        return self.store.issue_refund(order_id, customer_id, amount_cents, idempotency_key, provider="demo")

    def escalate_case(self, customer_id: str, order_id: str | None, reason: str,
                      details: dict[str, Any], actor_id: str) -> dict[str, Any]:
        return self.store.escalate(customer_id, order_id, reason, details)

    @staticmethod
    def idempotency_key(customer_id: str, order_id: str, amount_cents: int, request_id: str) -> str:
        raw = f"{customer_id}|{order_id}|{amount_cents}|{request_id}".encode()
        return hashlib.sha256(raw).hexdigest()
