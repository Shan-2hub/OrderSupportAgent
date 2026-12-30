# Integrations and operating modes

## Order-support model router

The order-support system's model layer only rewrites an already validated deterministic response. It cannot decide eligibility, change an order, or issue a refund.

| Provider | Default model | Configuration | Use |
|---|---|---|---|
| OpenAI | `gpt-6-luna` | `OPENAI_API_KEY`, `OPENAI_MODEL` | Simple response phrasing and first fallback |
| Anthropic | `claude-haiku-5-5` / `claude-sonnet-5-6` | `ANTHROPIC_API_KEY`, simple/complex model settings | Fast simple phrasing / complex explanation |
| Ollama | `qwen2.5:7b-instruct` | `USE_OLLAMA=true`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Optional local OpenAI-compatible inference |
| Deterministic | Rule-generated text | No credentials | Guaranteed fallback when providers are unavailable or a validation/budget check fails |

Each provider attempt reserves estimated request spend against `MAX_REQUEST_COST_USD` before it is called. Failed/time-out attempts retain the reservation because the provider may still have processed the request. Measured provider usage is written to `traces/cost_ledger.jsonl`. Prices are estimates. The router uses model-specific defaults; optional overrides are supported as `PROVIDER_MODEL_INPUT_USD_PER_1M` and `PROVIDER_MODEL_OUTPUT_USD_PER_1M` (for example, `ANTHROPIC_CLAUDE_SONNET_5_6_INPUT_USD_PER_1M`). OpenAI also supports provider-level `OPENAI_INPUT_USD_PER_1M` and `OPENAI_OUTPUT_USD_PER_1M`. Review and configure these for the models and account tier you actually use.

## Payments

`PAYMENT_MODE=demo` is the safe default. It records a demo refund row in SQLite and clearly tells the caller that no money moved. It does not call Stripe.

`PAYMENT_MODE=stripe` enables the Stripe Refunds REST adapter. It requires `STRIPE_SECRET_KEY`, a verified payment intent ID stored on the order (`pi_...`), sufficient remaining refundable cents, and a stable request-derived idempotency key. The adapter sets Stripe's `Idempotency-Key` header, uses a timeout, validates the response ID/status, and rejects failed/canceled refunds. The refundable balance is reserved transactionally before the external request; a certain 4xx rejection releases it, while network timeouts, malformed provider responses, and 5xx outcomes retain the reservation and escalate for manual reconciliation to prevent accidental duplicate refunds. The order seed data deliberately has no payment intent IDs; connect your own authenticated checkout/order system before enabling live refunds. Start with Stripe test-mode credentials and a Stripe test payment intent. Never put a live secret key in the ZIP or Git.

## HTTP API and authentication

FastAPI exposes `GET /health` and `POST /support/chat`. The chat endpoint requires a signed HMAC customer bearer token. The token subject determines the customer ID; the request body cannot choose a different customer. `dev-token` is disabled unless `ALLOW_DEV_TOKEN_ISSUER=true` and is intended only for a local demonstration. Replace it with your production identity provider before deployment.

## Topic 17 assessment panel

The assessor's panel loads `.env` before checking provider availability. With an OpenAI key only, it performs one OpenAI grading call and combines that result with the deterministic evidence baseline. The result is labelled `single_vendor_plus_deterministic`; `panel_complete=false` and `human_review_required=true` because it does not satisfy the requested two-vendor panel. With both OpenAI and Anthropic keys, the panel validates both responses, reconciles large disagreements conservatively, and records per-provider metrics. `--require-dual-panel` is intentionally strict and fails when both providers are not configured.

Stripe is not required for the assessment demo. Keep `PAYMENT_MODE=demo` when there is no Stripe key; demo refunds are local simulation records and no money moves.

## Candidate sandbox

Candidate code runs in a Docker container with `--network none`, resource limits, a read-only filesystem and read-only staged source. Private `.env` files and common credential-pattern files are excluded/rejected before staging. The candidate is not given the assessor's provider keys. Docker Desktop with Linux containers is required on Windows. Building the sandbox image may need network access to fetch the base image; candidate execution itself has no network.

## Integration limits

The bundled SQLite orders, customers and cases are synthetic demonstration data. Production integration requires a real order database, identity provider, webhook/reconciliation handling for payment state, persistent case queue, secrets manager, audit retention policy and deployment hardening. Provider/Stripe integrations are optional and have not been exercised against live accounts in this offline test run.
