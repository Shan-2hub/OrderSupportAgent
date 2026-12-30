from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class PaymentError(RuntimeError):
    def __init__(self, message: str, *, uncertain: bool = False) -> None:
        super().__init__(message)
        self.uncertain = uncertain


class StripePaymentGateway:
    """Minimal Stripe Refunds API adapter using stdlib HTTP; idempotency is passed to Stripe."""
    API_URL = "https://api.stripe.com/v1/refunds"

    def refund(self, payment_intent_id: str, amount_cents: int,
               idempotency_key: str, timeout: int = 15) -> dict[str, Any]:
        secret = os.getenv("STRIPE_SECRET_KEY", "").strip()
        if not secret:
            raise PaymentError("STRIPE_SECRET_KEY is missing; cannot submit a live refund")
        if not payment_intent_id or not payment_intent_id.startswith("pi_"):
            raise PaymentError("verified order has no valid Stripe payment_intent_id")
        if not isinstance(amount_cents, int) or amount_cents <= 0:
            raise PaymentError("refund amount must be a positive integer number of cents")
        if not idempotency_key or len(idempotency_key) > 128:
            raise PaymentError("a stable idempotency key of at most 128 characters is required")
        data = urlencode({"payment_intent": payment_intent_id, "amount": str(amount_cents)}).encode()
        request = Request(
            self.API_URL,
            data=data,
            headers={
                "Authorization": f"Bearer {secret}",
                "Content-Type": "application/x-www-form-urlencoded",
                "Idempotency-Key": idempotency_key,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            # Never propagate the request body or authorization header into traces.
            try:
                provider_error = json.loads(exc.read().decode("utf-8")).get("error", {}).get("type", "provider_error")
            except Exception:
                provider_error = "provider_error"
            raise PaymentError(f"Stripe refund request failed: {provider_error}", uncertain=exc.code >= 500) from exc
        except (URLError, TimeoutError) as exc:
            raise PaymentError(f"Stripe refund request failed: {type(exc).__name__}", uncertain=True) from exc
        refund_id = payload.get("id")
        status = payload.get("status")
        if not isinstance(refund_id, str) or not refund_id.startswith("re_") or status not in {
            "pending", "succeeded", "failed", "canceled", "requires_action"
        }:
            raise PaymentError("Stripe returned an invalid refund response", uncertain=True)
        if status in {"failed", "canceled"}:
            raise PaymentError(f"Stripe refund was not completed: {status}")
        return {"provider": "stripe", "provider_refund_id": refund_id, "provider_status": status}
