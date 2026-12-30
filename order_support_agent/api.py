from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agent import OrderSupportAgent
from .customer_auth import CustomerAuthError, issue_customer_token, verify_customer_token
from .passwords import hash_password, verify_password

app = FastAPI(
    title="Order Support Agent",
    version="2.0.0",
    description="A secure, policy-bounded and auditable order-support application.",
)
agent = OrderSupportAgent()


class SupportRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    order_id: str | None = Field(default=None, max_length=32)
    request_id: str | None = Field(default=None, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class RegisterRequest(LoginRequest):
    name: str = Field(min_length=2, max_length=80)


class DemoTokenRequest(BaseModel):
    customer_id: str = Field(pattern=r"^CUST-00[12]$")


def _token_secret() -> str:
    return os.getenv("CUSTOMER_TOKEN_SECRET", "").strip()


def _customer_from_header(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in to access your account.")
    try:
        return verify_customer_token(authorization.removeprefix("Bearer "), _token_secret())
    except CustomerAuthError as exc:
        raise HTTPException(status_code=401, detail="Your session is invalid or expired. Please sign in again.") from exc


def _public_customer(customer: dict) -> dict:
    return {
        "customer_id": customer["customer_id"],
        "email": customer["email"],
        "name": customer["name"],
    }


@app.get("/health")
def health() -> dict[str, str]:
    database = "postgresql" if os.getenv("DATABASE_URL") else "sqlite"
    try:
        agent.store.health_check()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database health check failed.") from exc
    return {
        "status": "ok",
        "service": "order-support-agent",
        "database": database,
        "payment_mode": os.getenv("PAYMENT_MODE", "demo"),
    }


@app.post("/auth/register")
def register(request: RegisterRequest) -> dict:
    if not _token_secret():
        raise HTTPException(status_code=503, detail="Account authentication is not configured.")
    email = request.email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    try:
        password_hash = hash_password(request.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    customer_id = "CUS-" + uuid.uuid4().hex[:10].upper()
    try:
        customer = agent.store.create_customer(
            customer_id, email, request.name.strip(), password_hash
        )
    except Exception as exc:
        if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
            raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
        raise HTTPException(status_code=500, detail="We couldn't create your account. Please try again.") from exc
    token = issue_customer_token(customer_id, _token_secret())
    return {"access_token": token, "token_type": "bearer", "customer": _public_customer(customer)}


@app.post("/auth/login")
def login(request: LoginRequest) -> dict:
    if not _token_secret():
        raise HTTPException(status_code=503, detail="Account authentication is not configured.")
    customer = agent.store.get_customer_by_email(request.email.strip().lower())
    if not customer or not verify_password(request.password, customer["password_hash"]):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    token = issue_customer_token(customer["customer_id"], _token_secret())
    return {"access_token": token, "token_type": "bearer", "customer": _public_customer(customer)}


@app.post("/auth/demo-token")
def demo_token(request: DemoTokenRequest) -> dict:
    enabled = os.getenv("ALLOW_DEMO_LOGIN", "false").lower() == "true"
    if not enabled or os.getenv("PAYMENT_MODE", "demo").lower() != "demo":
        raise HTTPException(status_code=404, detail="Demo sign-in is disabled.")
    if not _token_secret():
        raise HTTPException(status_code=503, detail="Account authentication is not configured.")
    customer = agent.store.get_customer_by_id(request.customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="Demo account was not found.")
    token = issue_customer_token(customer["customer_id"], _token_secret())
    return {"access_token": token, "token_type": "bearer", "customer": _public_customer(customer)}


@app.get("/auth/me")
def auth_me(authorization: str | None = Header(default=None)) -> dict:
    customer_id = _customer_from_header(authorization)
    customer = agent.store.get_customer_by_id(customer_id)
    if not customer:
        raise HTTPException(status_code=401, detail="Customer account no longer exists.")
    return {"customer": _public_customer(customer)}


@app.get("/support/dashboard")
def support_dashboard(authorization: str | None = Header(default=None)) -> dict:
    customer_id = _customer_from_header(authorization)
    policy = agent.store.get_policy()
    policy["self_service_refund_limit_usd"] = agent.settings.refund_escalation_threshold_usd
    return {
        "orders": agent.store.list_orders(customer_id),
        "refunds": agent.store.list_refunds(customer_id),
        "policy": policy,
    }


@app.get("/support/policy")
def support_policy(authorization: str | None = Header(default=None)) -> dict:
    _customer_from_header(authorization)
    policy = agent.store.get_policy()
    policy["self_service_refund_limit_usd"] = agent.settings.refund_escalation_threshold_usd
    return policy


@app.post("/support/chat")
def support_chat(
    request: SupportRequest,
    authorization: str | None = Header(default=None),
) -> dict:
    customer_id = _customer_from_header(authorization)
    try:
        return agent.handle(
            customer_id,
            request.message,
            order_id=request.order_id,
            request_id=request.request_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Request could not be completed: {type(exc).__name__}",
        ) from exc


# The customer UI is served by the same API origin to avoid leaking bearer tokens to
# third-party origins. The files are also included in the container image.
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIR)), name="assets")

    @app.get("/", include_in_schema=False)
    def frontend() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")
