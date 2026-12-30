from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from order_support_agent.api import app


def test_customer_registration_login_and_dashboard(monkeypatch):
    monkeypatch.setenv("CUSTOMER_TOKEN_SECRET", "test-secret-for-web-auth-only")
    email = f"customer-{uuid.uuid4().hex[:10]}@example.test"
    client = TestClient(app)

    registered = client.post("/auth/register", json={
        "name": "Taylor Test",
        "email": email,
        "password": "TestPassword123!",
    })
    assert registered.status_code == 200
    payload = registered.json()
    assert payload["customer"]["email"] == email
    token = payload["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["customer"]["name"] == "Taylor Test"

    dashboard = client.get("/support/dashboard", headers=headers)
    assert dashboard.status_code == 200
    assert dashboard.json()["orders"] == []
    assert dashboard.json()["refunds"] == []
    assert dashboard.json()["policy"]["self_service_refund_limit_usd"] == 50.0

    login = client.post("/auth/login", json={"email": email, "password": "TestPassword123!"})
    assert login.status_code == 200
    assert login.json()["customer"]["customer_id"] == payload["customer"]["customer_id"]


def test_customer_login_rejects_wrong_password(monkeypatch):
    monkeypatch.setenv("CUSTOMER_TOKEN_SECRET", "test-secret-for-web-auth-only")
    email = f"customer-{uuid.uuid4().hex[:10]}@example.test"
    client = TestClient(app)
    client.post("/auth/register", json={
        "name": "Taylor Test",
        "email": email,
        "password": "TestPassword123!",
    })
    response = client.post("/auth/login", json={"email": email, "password": "wrong-password"})
    assert response.status_code == 401


def test_demo_login_requires_flag_and_only_uses_seeded_customer(monkeypatch):
    monkeypatch.setenv("CUSTOMER_TOKEN_SECRET", "test-secret-for-web-auth-only")
    client = TestClient(app)
    monkeypatch.setenv("ALLOW_DEMO_LOGIN", "false")
    assert client.post("/auth/demo-token", json={"customer_id": "CUST-001"}).status_code == 404

    monkeypatch.setenv("ALLOW_DEMO_LOGIN", "true")
    monkeypatch.setenv("PAYMENT_MODE", "demo")
    allowed = client.post("/auth/demo-token", json={"customer_id": "CUST-001"})
    assert allowed.status_code == 200
    denied = client.post("/auth/demo-token", json={"customer_id": "CUST-999"})
    assert denied.status_code == 422



def test_customer_frontend_and_assets_are_served_same_origin():
    client = TestClient(app)
    page = client.get("/")
    assert page.status_code == 200
    assert "Order Support" in page.text
    assert 'id="auth-screen"' in page.text

    assets = client.get("/assets/app.js")
    assert assets.status_code == 200
    assert "support/dashboard" in assets.text
