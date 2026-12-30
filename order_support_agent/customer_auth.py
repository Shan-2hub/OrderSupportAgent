from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time


class CustomerAuthError(ValueError):
    pass


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def issue_customer_token(customer_id: str, secret: str, ttl_seconds: int = 3600) -> str:
    if not customer_id or not secret:
        raise CustomerAuthError("customer_id and signing secret are required")
    now = int(time.time())
    payload = _b64(json.dumps({"sub": customer_id, "iat": now, "exp": now + ttl_seconds},
                              separators=(",", ":")).encode())
    signature = _b64(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{signature}"


def verify_customer_token(token: str, secret: str) -> str:
    if not secret or "." not in token:
        raise CustomerAuthError("customer token is invalid or token signing secret is not configured")
    payload_part, signature = token.split(".", 1)
    expected = _b64(hmac.new(secret.encode(), payload_part.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        raise CustomerAuthError("customer token signature is invalid")
    try:
        raw = base64.urlsafe_b64decode(payload_part + "=" * (-len(payload_part) % 4))
        payload = json.loads(raw)
        customer_id = payload["sub"]
        expires = int(payload["exp"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise CustomerAuthError("customer token payload is invalid") from exc
    if not isinstance(customer_id, str) or not customer_id or expires < int(time.time()):
        raise CustomerAuthError("customer token has expired or is malformed")
    return customer_id


def dev_token(customer_id: str, ttl_seconds: int = 3600) -> str:
    if os.getenv("ALLOW_DEV_TOKEN_ISSUER", "false").lower() != "true":
        raise CustomerAuthError("dev token issuer is disabled; set ALLOW_DEV_TOKEN_ISSUER=true only for local testing")
    secret = os.getenv("CUSTOMER_TOKEN_SECRET", "")
    if not secret:
        raise CustomerAuthError("CUSTOMER_TOKEN_SECRET must be configured")
    return issue_customer_token(customer_id, secret, ttl_seconds)
