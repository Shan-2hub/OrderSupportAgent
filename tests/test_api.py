from __future__ import annotations

import os
from fastapi.testclient import TestClient

from order_support_agent.customer_auth import issue_customer_token
from order_support_agent.api import app


def test_api_health_and_authenticated_support_chat(monkeypatch):
    secret = "test-only-secret-not-for-production"
    monkeypatch.setenv("CUSTOMER_TOKEN_SECRET", secret)
    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    token = issue_customer_token("CUST-001", secret)
    response = client.post("/support/chat", headers={"Authorization": f"Bearer {token}"}, json={
        "message": "Where is order ORD-1001?",
        "order_id": "ORD-1001",
        "request_id": "api-test-order-lookup",
    })
    assert response.status_code == 200
    assert response.json()["status"] == "ACCEPT"
    assert "delivered" in response.json()["message"]

    unauthenticated = client.post("/support/chat", json={"message": "Where is ORD-1001?"})
    assert unauthenticated.status_code == 401
