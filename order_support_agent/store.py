from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class OrderStore:
    def __init__(self, path: str | Path = "data/orders.sqlite3") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a transaction-scoped connection and always close its file handle.

        sqlite3.Connection's built-in context manager commits/rolls back but does
        not close the connection. Explicit closure is essential on Windows, where
        an open SQLite handle prevents TemporaryDirectory cleanup.
        """
        conn = sqlite3.connect(self.path, timeout=10.0)
        conn.row_factory = sqlite3.Row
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
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS orders (
              order_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, status TEXT NOT NULL,
              total_cents INTEGER NOT NULL, refundable_cents INTEGER NOT NULL,
              currency TEXT NOT NULL DEFAULT 'USD', updated_at TEXT NOT NULL, payment_intent_id TEXT
            );
            CREATE TABLE IF NOT EXISTS refunds (
              refund_id INTEGER PRIMARY KEY AUTOINCREMENT, idempotency_key TEXT NOT NULL UNIQUE,
              order_id TEXT NOT NULL, customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL,
              status TEXT NOT NULL, provider TEXT NOT NULL DEFAULT 'demo', provider_refund_id TEXT,
              created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS escalations (
              escalation_id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT NOT NULL,
              order_id TEXT, reason TEXT NOT NULL, details TEXT NOT NULL,
              created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS customers (
              customer_id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
              password_hash TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """)
            order_columns = {row[1] for row in conn.execute("PRAGMA table_info(orders)")}
            if "payment_intent_id" not in order_columns:
                conn.execute("ALTER TABLE orders ADD COLUMN payment_intent_id TEXT")
            refund_columns = {row[1] for row in conn.execute("PRAGMA table_info(refunds)")}
            if "provider" not in refund_columns:
                conn.execute("ALTER TABLE refunds ADD COLUMN provider TEXT NOT NULL DEFAULT 'demo'")
            if "provider_refund_id" not in refund_columns:
                conn.execute("ALTER TABLE refunds ADD COLUMN provider_refund_id TEXT")

    def seed_demo_data(self) -> None:
        orders = [
            ("ORD-1001", "CUST-001", "delivered", 7500, 7500, "USD", "2026-12-28", None),
            ("ORD-1002", "CUST-001", "shipped", 12900, 0, "USD", "2026-12-29", None),
            ("ORD-2001", "CUST-002", "delivered", 2500, 2500, "USD", "2026-12-27", None),
        ]
        with self.connect() as conn:
            conn.executemany("INSERT OR IGNORE INTO orders (order_id,customer_id,status,total_cents,refundable_cents,currency,updated_at,payment_intent_id) VALUES (?,?,?,?,?,?,?,?)", orders)
        from .passwords import hash_password
        password = hash_password("DemoPass123!")
        with self.connect() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO customers (customer_id,email,name,password_hash) VALUES (?,?,?,?)",
                [
                    ("CUST-001", "alex@example.demo", "Alex Morgan", password),
                    ("CUST-002", "jordan@example.demo", "Jordan Lee", password),
                ],
            )

    def get_order(self, order_id: str, customer_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM orders WHERE order_id=? AND customer_id=?",
                               (order_id, customer_id)).fetchone()
        return dict(row) if row else None

    def get_policy(self) -> dict[str, Any]:
        return {"refund_window_days": 30, "self_service_refund_limit_usd": 50.0,
                "refunds_require_verified_order": True, "large_refunds_require_human_approval": True,
                "supported_topics": ["orders", "shipping", "returns", "refunds", "policy"]}

    def issue_refund(self, order_id: str, customer_id: str, amount_cents: int,
                     idempotency_key: str, provider: str = "demo",
                     provider_refund_id: str | None = None, provider_status: str | None = None) -> dict[str, Any]:
        if amount_cents <= 0:
            raise ValueError("refund amount must be positive")
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT * FROM refunds WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if existing:
                return {"status": "already_processed", "refund_id": existing["refund_id"],
                        "amount_cents": existing["amount_cents"], "provider": existing["provider"],
                        "provider_refund_id": existing["provider_refund_id"],
                        "provider_status": existing["status"], "idempotent": True}
            order = conn.execute("SELECT * FROM orders WHERE order_id=? AND customer_id=?",
                                 (order_id, customer_id)).fetchone()
            if not order:
                raise PermissionError("order not found for this customer")
            if amount_cents > order["refundable_cents"]:
                raise ValueError("refund exceeds refundable balance")
            stored_status = provider_status or ("demo_recorded" if provider == "demo" else "submitted")
            cur = conn.execute("INSERT INTO refunds (idempotency_key,order_id,customer_id,amount_cents,status,provider,provider_refund_id) VALUES (?,?,?,?,?,?,?)",
                               (idempotency_key, order_id, customer_id, amount_cents, stored_status, provider, provider_refund_id))
            conn.execute("UPDATE orders SET refundable_cents=refundable_cents-? WHERE order_id=?",
                         (amount_cents, order_id))
            return {"status": stored_status, "refund_id": cur.lastrowid,
                    "amount_cents": amount_cents, "provider": provider,
                    "provider_refund_id": provider_refund_id, "provider_status": provider_status,
                    "idempotent": False}


    def reserve_external_refund(self, order_id: str, customer_id: str, amount_cents: int,
                                idempotency_key: str) -> dict[str, Any]:
        """Atomically reserve refundable balance before an external payment request."""
        if amount_cents <= 0:
            raise ValueError("refund amount must be positive")
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT * FROM refunds WHERE idempotency_key=?",
                                    (idempotency_key,)).fetchone()
            if existing:
                return {"status": existing["status"], "refund_id": existing["refund_id"],
                        "amount_cents": existing["amount_cents"], "provider": existing["provider"],
                        "provider_refund_id": existing["provider_refund_id"],
                        "provider_status": existing["status"], "idempotent": True}
            order = conn.execute("SELECT * FROM orders WHERE order_id=? AND customer_id=?",
                                 (order_id, customer_id)).fetchone()
            if not order:
                raise PermissionError("order not found for this customer")
            if amount_cents > order["refundable_cents"]:
                raise ValueError("refund exceeds refundable balance")
            cursor = conn.execute(
                "INSERT INTO refunds (idempotency_key,order_id,customer_id,amount_cents,status,provider) "
                "VALUES (?,?,?,?,?,?)",
                (idempotency_key, order_id, customer_id, amount_cents, "pending_external", "stripe"),
            )
            conn.execute("UPDATE orders SET refundable_cents=refundable_cents-? WHERE order_id=? AND customer_id=?",
                         (amount_cents, order_id, customer_id))
            return {"status": "pending_external", "refund_id": cursor.lastrowid,
                    "amount_cents": amount_cents, "provider": "stripe",
                    "provider_status": "pending_external", "idempotent": False}

    def finalize_external_refund(self, idempotency_key: str, provider_refund_id: str,
                                 provider_status: str) -> dict[str, Any]:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT * FROM refunds WHERE idempotency_key=?",
                                    (idempotency_key,)).fetchone()
            if not existing:
                raise ValueError("external refund reservation was not found")
            if existing["status"] == "pending_external":
                conn.execute("UPDATE refunds SET status=?, provider_refund_id=? WHERE idempotency_key=?",
                             (provider_status, provider_refund_id, idempotency_key))
            elif existing["provider_refund_id"] != provider_refund_id:
                raise ValueError("external refund reservation already has a different provider reference")
            row = conn.execute("SELECT * FROM refunds WHERE idempotency_key=?",
                               (idempotency_key,)).fetchone()
            return {"status": row["status"], "refund_id": row["refund_id"],
                    "amount_cents": row["amount_cents"], "provider": row["provider"],
                    "provider_refund_id": row["provider_refund_id"],
                    "provider_status": row["status"], "idempotent": False}

    def fail_external_refund(self, idempotency_key: str) -> dict[str, Any] | None:
        """Release a reservation only when the provider explicitly rejected the request."""
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM refunds WHERE idempotency_key=?",
                               (idempotency_key,)).fetchone()
            if not row:
                return None
            if row["status"] == "pending_external":
                conn.execute("UPDATE refunds SET status='failed' WHERE idempotency_key=?",
                             (idempotency_key,))
                conn.execute("UPDATE orders SET refundable_cents=refundable_cents+? WHERE order_id=? AND customer_id=?",
                             (row["amount_cents"], row["order_id"], row["customer_id"]))
            return {"status": "failed" if row["status"] == "pending_external" else row["status"],
                    "refund_id": row["refund_id"], "amount_cents": row["amount_cents"],
                    "provider": row["provider"], "idempotent": True}

    def escalate(self, customer_id: str, order_id: str | None, reason: str, details: dict[str, Any]) -> dict[str, Any]:
        with self.connect() as conn:
            cur = conn.execute("INSERT INTO escalations (customer_id,order_id,reason,details) VALUES (?,?,?,?)",
                               (customer_id, order_id, reason, json.dumps(details, sort_keys=True)))
            return {"status": "escalated", "case_id": cur.lastrowid, "reason": reason}


    def list_orders(self, customer_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT order_id,customer_id,status,total_cents,refundable_cents,currency,updated_at
                   FROM orders WHERE customer_id=? ORDER BY updated_at DESC, order_id""",
                (customer_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_refunds(self, customer_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT refund_id,order_id,amount_cents,status,provider,created_at
                   FROM refunds WHERE customer_id=? ORDER BY created_at DESC,refund_id DESC""",
                (customer_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_customer_by_email(self, email: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM customers WHERE lower(email)=lower(?)", (email,)).fetchone()
        return dict(row) if row else None

    def get_customer_by_id(self, customer_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM customers WHERE customer_id=?", (customer_id,)).fetchone()
        return dict(row) if row else None

    def create_customer(self, customer_id: str, email: str, name: str, password_hash: str) -> dict[str, Any]:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO customers (customer_id,email,name,password_hash) VALUES (?,?,?,?)",
                (customer_id, email.lower(), name, password_hash),
            )
        return {"customer_id": customer_id, "email": email.lower(), "name": name}


    def health_check(self) -> bool:
        with self.connect() as conn:
            conn.execute("SELECT 1").fetchone()
        return True
