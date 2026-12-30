from __future__ import annotations

import json
from io import BytesIO

import pytest

import order_support_agent.payment as payment
from order_support_agent.payment import PaymentError, StripePaymentGateway


class FakeHTTPResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


def test_stripe_gateway_sends_verified_refund_and_idempotency_header(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_synthetic_only")
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeHTTPResponse({"id": "re_synthetic_123", "status": "succeeded"})

    monkeypatch.setattr(payment, "urlopen", fake_urlopen)
    result = StripePaymentGateway().refund("pi_synthetic_123", 2500, "idem-key-123")
    assert result == {"provider": "stripe", "provider_refund_id": "re_synthetic_123", "provider_status": "succeeded"}
    request = captured["request"]
    assert request.get_header("Idempotency-key") == "idem-key-123"
    assert b"amount=2500" in request.data
    assert b"payment_intent=pi_synthetic_123" in request.data
    assert captured["timeout"] == 15


def test_stripe_gateway_rejects_missing_secret_invalid_intent_and_amount(monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    with pytest.raises(PaymentError, match="STRIPE_SECRET_KEY"):
        StripePaymentGateway().refund("pi_synthetic", 100, "key")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_synthetic_only")
    with pytest.raises(PaymentError, match="payment_intent_id"):
        StripePaymentGateway().refund("not-a-payment-intent", 100, "key")
    with pytest.raises(PaymentError, match="positive integer"):
        StripePaymentGateway().refund("pi_synthetic", 0, "key")


def test_stripe_gateway_quarantines_failed_provider_response(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_synthetic_only")
    monkeypatch.setattr(payment, "urlopen", lambda *args, **kwargs: FakeHTTPResponse({"id": "re_failed", "status": "failed"}))
    with pytest.raises(PaymentError, match="not completed"):
        StripePaymentGateway().refund("pi_synthetic", 100, "key")


def test_refund_balance_is_reserved_before_external_call_and_released_on_certain_rejection(tmp_path, monkeypatch):
    from order_support_agent.observability import JsonlTracer
    from order_support_agent.store import OrderStore
    from order_support_agent.tools.registry import ToolError, ToolRegistry

    monkeypatch.setenv("PAYMENT_MODE", "stripe")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    store = OrderStore(tmp_path / "reserve-failure.sqlite3")
    store.seed_demo_data()
    with store.connect() as conn:
        conn.execute("UPDATE orders SET payment_intent_id=? WHERE order_id=?", ("pi_test_123", "ORD-1001"))
    registry = ToolRegistry(store, JsonlTracer(tmp_path / "reserve-failure.jsonl"))
    before = store.get_order("ORD-1001", "CUST-001")["refundable_cents"]
    with pytest.raises(ToolError, match="provider rejected"):
        registry.invoke("issue_refund", role="support_agent", actor_id="CUST-001",
                        order_id="ORD-1001", customer_id="CUST-001", amount_cents=1000,
                        idempotency_key="certain-reject-key")
    after = store.get_order("ORD-1001", "CUST-001")["refundable_cents"]
    assert after == before
    with store.connect() as conn:
        row = conn.execute("SELECT status FROM refunds WHERE idempotency_key=?", ("certain-reject-key",)).fetchone()
    assert row["status"] == "failed"


def test_uncertain_stripe_outcome_keeps_reservation_and_prevents_resubmission(tmp_path, monkeypatch):
    from order_support_agent.observability import JsonlTracer
    from order_support_agent.store import OrderStore
    from order_support_agent.tools import registry as registry_module
    from order_support_agent.tools.registry import ToolRegistry

    monkeypatch.setenv("PAYMENT_MODE", "stripe")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_synthetic_only")
    store = OrderStore(tmp_path / "reserve-uncertain.sqlite3")
    store.seed_demo_data()
    with store.connect() as conn:
        conn.execute("UPDATE orders SET payment_intent_id=? WHERE order_id=?", ("pi_test_123", "ORD-1001"))

    class UncertainGateway:
        calls = 0

        def refund(self, *args, **kwargs):
            self.calls += 1
            raise PaymentError("simulated timeout", uncertain=True)

    gateway = UncertainGateway()
    monkeypatch.setattr(registry_module, "StripePaymentGateway", lambda: gateway)
    registry = ToolRegistry(store, JsonlTracer(tmp_path / "reserve-uncertain.jsonl"))
    first = registry.invoke("issue_refund", role="support_agent", actor_id="CUST-001",
                            order_id="ORD-1001", customer_id="CUST-001", amount_cents=1000,
                            idempotency_key="uncertain-key")
    second = registry.invoke("issue_refund", role="support_agent", actor_id="CUST-001",
                             order_id="ORD-1001", customer_id="CUST-001", amount_cents=1000,
                             idempotency_key="uncertain-key")
    assert first["requires_manual_reconciliation"] is True
    assert second["idempotent"] is True
    assert second["status"] == "pending_external"
    assert gateway.calls == 1
    assert store.get_order("ORD-1001", "CUST-001")["refundable_cents"] == 6500


def test_stripe_server_error_is_treated_as_uncertain(monkeypatch):
    from urllib.error import HTTPError

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_synthetic_only")

    def raise_server_error(*args, **kwargs):
        raise HTTPError("https://api.stripe.com/v1/refunds", 500, "server error", {}, BytesIO(b'{"error":{"type":"api_error"}}'))

    monkeypatch.setattr(payment, "urlopen", raise_server_error)
    with pytest.raises(PaymentError) as captured:
        StripePaymentGateway().refund("pi_synthetic_123", 2500, "server-error-key")
    assert captured.value.uncertain is True


def test_stripe_client_error_is_a_certain_rejection(monkeypatch):
    from urllib.error import HTTPError

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_synthetic_only")

    def raise_client_error(*args, **kwargs):
        raise HTTPError("https://api.stripe.com/v1/refunds", 400, "bad request", {}, BytesIO(b'{"error":{"type":"invalid_request_error"}}'))

    monkeypatch.setattr(payment, "urlopen", raise_client_error)
    with pytest.raises(PaymentError) as captured:
        StripePaymentGateway().refund("pi_synthetic_123", 2500, "client-error-key")
    assert captured.value.uncertain is False
