from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .passwords import hash_password


class PostgresOrderStore:
    """PostgreSQL implementation of the order store contract used by the agent."""

    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = (dsn or os.getenv("DATABASE_URL", "")).strip()
        if not self.dsn:
            raise ValueError("DATABASE_URL is required for PostgresOrderStore")
        if self.dsn.startswith("postgres://"):
            self.dsn = "postgresql://" + self.dsn.removeprefix("postgres://")
        self._init()

    @contextmanager
    def connect(self) -> Iterator[psycopg.Connection]:
        conn = psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=10)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init(self) -> None:
        with self.connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS customers (
                    customer_id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL REFERENCES customers(customer_id),
                    status TEXT NOT NULL,
                    total_cents BIGINT NOT NULL CHECK (total_cents >= 0),
                    refundable_cents BIGINT NOT NULL CHECK (refundable_cents >= 0),
                    currency TEXT NOT NULL DEFAULT 'USD',
                    updated_at TEXT NOT NULL,
                    payment_intent_id TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS refunds (
                    refund_id BIGSERIAL PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    order_id TEXT NOT NULL REFERENCES orders(order_id),
                    customer_id TEXT NOT NULL REFERENCES customers(customer_id),
                    amount_cents BIGINT NOT NULL CHECK (amount_cents > 0),
                    status TEXT NOT NULL,
                    provider TEXT NOT NULL DEFAULT 'demo',
                    provider_refund_id TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS escalations (
                    escalation_id BIGSERIAL PRIMARY KEY,
                    customer_id TEXT NOT NULL REFERENCES customers(customer_id),
                    order_id TEXT REFERENCES orders(order_id),
                    reason TEXT NOT NULL,
                    details JSONB NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id, updated_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_refunds_customer ON refunds(customer_id, created_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_escalations_customer ON escalations(customer_id, created_at DESC)")

    def seed_demo_data(self) -> None:
        demo_password = hash_password("DemoPass123!")
        demo_customers = [
            ("CUST-001", "alex@example.demo", "Alex Morgan", demo_password),
            ("CUST-002", "jordan@example.demo", "Jordan Lee", demo_password),
        ]
        with self.connect() as conn:
            for customer in demo_customers:
                conn.execute(
                    """INSERT INTO customers(customer_id,email,name,password_hash)
                       VALUES (%s,%s,%s,%s) ON CONFLICT(customer_id) DO NOTHING""",
                    customer,
                )
            orders = [
                ("ORD-1001", "CUST-001", "delivered", 7500, 7500, "USD", "2026-12-28", None),
                ("ORD-1002", "CUST-001", "shipped", 12900, 0, "USD", "2026-12-29", None),
                ("ORD-2001", "CUST-002", "delivered", 2500, 2500, "USD", "2026-12-27", None),
            ]
            for order in orders:
                conn.execute(
                    """INSERT INTO orders(order_id,customer_id,status,total_cents,refundable_cents,currency,updated_at,payment_intent_id)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(order_id) DO NOTHING""",
                    order,
                )

    def get_order(self, order_id: str, customer_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM orders WHERE order_id=%s AND customer_id=%s",
                (order_id, customer_id),
            ).fetchone()
        return dict(row) if row else None

    def list_orders(self, customer_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT order_id,customer_id,status,total_cents,refundable_cents,currency,updated_at
                   FROM orders WHERE customer_id=%s ORDER BY updated_at DESC, order_id""",
                (customer_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_refunds(self, customer_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT refund_id,order_id,amount_cents,status,provider,created_at
                   FROM refunds WHERE customer_id=%s ORDER BY created_at DESC,refund_id DESC""",
                (customer_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_policy(self) -> dict[str, Any]:
        return {
            "refund_window_days": 30,
            "self_service_refund_limit_usd": 50.0,
            "refunds_require_verified_order": True,
            "large_refunds_require_human_approval": True,
            "supported_topics": ["orders", "shipping", "returns", "refunds", "policy"],
        }

    def get_customer_by_email(self, email: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM customers WHERE lower(email)=lower(%s)", (email,)).fetchone()
        return dict(row) if row else None

    def get_customer_by_id(self, customer_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM customers WHERE customer_id=%s", (customer_id,)).fetchone()
        return dict(row) if row else None

    def create_customer(self, customer_id: str, email: str, name: str, password_hash: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                """INSERT INTO customers(customer_id,email,name,password_hash)
                   VALUES (%s,%s,%s,%s)
                   RETURNING customer_id,email,name,created_at""",
                (customer_id, email.lower(), name, password_hash),
            ).fetchone()
        return dict(row)

    def issue_refund(self, order_id: str, customer_id: str, amount_cents: int,
                     idempotency_key: str, provider: str = "demo",
                     provider_refund_id: str | None = None, provider_status: str | None = None) -> dict[str, Any]:
        if amount_cents <= 0:
            raise ValueError("refund amount must be positive")
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM refunds WHERE idempotency_key=%s FOR UPDATE", (idempotency_key,)
            ).fetchone()
            if existing:
                return {
                    "status": "already_processed", "refund_id": existing["refund_id"],
                    "amount_cents": existing["amount_cents"], "provider": existing["provider"],
                    "provider_refund_id": existing["provider_refund_id"],
                    "provider_status": existing["status"], "idempotent": True,
                }
            order = conn.execute(
                "SELECT * FROM orders WHERE order_id=%s AND customer_id=%s FOR UPDATE",
                (order_id, customer_id),
            ).fetchone()
            if not order:
                raise PermissionError("order not found for this customer")
            if amount_cents > order["refundable_cents"]:
                raise ValueError("refund exceeds refundable balance")
            stored_status = provider_status or ("demo_recorded" if provider == "demo" else "submitted")
            row = conn.execute(
                """INSERT INTO refunds(idempotency_key,order_id,customer_id,amount_cents,status,provider,provider_refund_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING refund_id""",
                (idempotency_key, order_id, customer_id, amount_cents, stored_status, provider, provider_refund_id),
            ).fetchone()
            conn.execute(
                "UPDATE orders SET refundable_cents=refundable_cents-%s WHERE order_id=%s AND customer_id=%s",
                (amount_cents, order_id, customer_id),
            )
            return {
                "status": stored_status, "refund_id": row["refund_id"], "amount_cents": amount_cents,
                "provider": provider, "provider_refund_id": provider_refund_id,
                "provider_status": provider_status, "idempotent": False,
            }

    def reserve_external_refund(self, order_id: str, customer_id: str, amount_cents: int,
                                idempotency_key: str) -> dict[str, Any]:
        if amount_cents <= 0:
            raise ValueError("refund amount must be positive")
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM refunds WHERE idempotency_key=%s FOR UPDATE", (idempotency_key,)
            ).fetchone()
            if existing:
                return {
                    "status": existing["status"], "refund_id": existing["refund_id"],
                    "amount_cents": existing["amount_cents"], "provider": existing["provider"],
                    "provider_refund_id": existing["provider_refund_id"],
                    "provider_status": existing["status"], "idempotent": True,
                }
            order = conn.execute(
                "SELECT * FROM orders WHERE order_id=%s AND customer_id=%s FOR UPDATE",
                (order_id, customer_id),
            ).fetchone()
            if not order:
                raise PermissionError("order not found for this customer")
            if amount_cents > order["refundable_cents"]:
                raise ValueError("refund exceeds refundable balance")
            row = conn.execute(
                """INSERT INTO refunds(idempotency_key,order_id,customer_id,amount_cents,status,provider)
                   VALUES (%s,%s,%s,%s,%s,%s) RETURNING refund_id""",
                (idempotency_key, order_id, customer_id, amount_cents, "pending_external", "stripe"),
            ).fetchone()
            conn.execute(
                "UPDATE orders SET refundable_cents=refundable_cents-%s WHERE order_id=%s AND customer_id=%s",
                (amount_cents, order_id, customer_id),
            )
            return {
                "status": "pending_external", "refund_id": row["refund_id"], "amount_cents": amount_cents,
                "provider": "stripe", "provider_status": "pending_external", "idempotent": False,
            }

    def finalize_external_refund(self, idempotency_key: str, provider_refund_id: str,
                                 provider_status: str) -> dict[str, Any]:
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT * FROM refunds WHERE idempotency_key=%s FOR UPDATE", (idempotency_key,)
            ).fetchone()
            if not existing:
                raise ValueError("external refund reservation was not found")
            if existing["status"] == "pending_external":
                conn.execute(
                    "UPDATE refunds SET status=%s,provider_refund_id=%s WHERE idempotency_key=%s",
                    (provider_status, provider_refund_id, idempotency_key),
                )
            elif existing["provider_refund_id"] != provider_refund_id:
                raise ValueError("external refund reservation already has a different provider reference")
            row = conn.execute("SELECT * FROM refunds WHERE idempotency_key=%s", (idempotency_key,)).fetchone()
            return {
                "status": row["status"], "refund_id": row["refund_id"], "amount_cents": row["amount_cents"],
                "provider": row["provider"], "provider_refund_id": row["provider_refund_id"],
                "provider_status": row["status"], "idempotent": False,
            }

    def fail_external_refund(self, idempotency_key: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM refunds WHERE idempotency_key=%s FOR UPDATE", (idempotency_key,)
            ).fetchone()
            if not row:
                return None
            if row["status"] == "pending_external":
                conn.execute("UPDATE refunds SET status='failed' WHERE idempotency_key=%s", (idempotency_key,))
                conn.execute(
                    "UPDATE orders SET refundable_cents=refundable_cents+%s WHERE order_id=%s AND customer_id=%s",
                    (row["amount_cents"], row["order_id"], row["customer_id"]),
                )
            return {
                "status": "failed" if row["status"] == "pending_external" else row["status"],
                "refund_id": row["refund_id"], "amount_cents": row["amount_cents"],
                "provider": row["provider"], "idempotent": True,
            }

    def escalate(self, customer_id: str, order_id: str | None, reason: str,
                 details: dict[str, Any]) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                """INSERT INTO escalations(customer_id,order_id,reason,details)
                   VALUES (%s,%s,%s,%s) RETURNING escalation_id""",
                (customer_id, order_id, reason, Jsonb(details)),
            ).fetchone()
        return {"status": "escalated", "case_id": row["escalation_id"], "reason": reason}


    def health_check(self) -> bool:
        with self.connect() as conn:
            conn.execute("SELECT 1").fetchone()
        return True
