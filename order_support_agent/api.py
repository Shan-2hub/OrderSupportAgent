from __future__ import annotations

import os
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .agent import OrderSupportAgent
from .customer_auth import CustomerAuthError, verify_customer_token

app = FastAPI(title="Order Support Agent", version="1.0.0",
              description="Policy-bounded, auditable order-support agent")
agent = OrderSupportAgent()


class SupportRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    order_id: str | None = Field(default=None, max_length=32)
    request_id: str | None = Field(default=None, max_length=128)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "order-support-agent"}


@app.post("/support/chat")
def support_chat(request: SupportRequest, authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="A signed customer bearer token is required")
    try:
        customer_id = verify_customer_token(
            authorization.removeprefix("Bearer "), os.getenv("CUSTOMER_TOKEN_SECRET", "")
        )
    except CustomerAuthError as exc:
        raise HTTPException(status_code=401, detail="Customer authentication failed") from exc
    try:
        return agent.handle(customer_id, request.message,
                            order_id=request.order_id, request_id=request.request_id)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Request could not be completed: {type(exc).__name__}") from exc
