-- Order Support Agent schema (PostgreSQL 14+).
-- The PostgresOrderStore applies equivalent idempotent DDL at startup.
CREATE TABLE IF NOT EXISTS customers (
  customer_id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS orders (
  order_id TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL REFERENCES customers(customer_id),
  status TEXT NOT NULL,
  total_cents BIGINT NOT NULL CHECK (total_cents >= 0),
  refundable_cents BIGINT NOT NULL CHECK (refundable_cents >= 0),
  currency TEXT NOT NULL DEFAULT 'USD',
  updated_at TEXT NOT NULL,
  payment_intent_id TEXT
);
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
);
CREATE TABLE IF NOT EXISTS escalations (
  escalation_id BIGSERIAL PRIMARY KEY,
  customer_id TEXT NOT NULL REFERENCES customers(customer_id),
  order_id TEXT REFERENCES orders(order_id),
  reason TEXT NOT NULL,
  details JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_refunds_customer ON refunds(customer_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_escalations_customer ON escalations(customer_id, created_at DESC);
