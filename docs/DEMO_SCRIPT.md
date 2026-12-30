# Suggested end-to-end demonstration script (6–8 minutes)

## 1. Project and test overview

From the project root, run:

```powershell
python -m pytest -q
python -m assessment_agent.cli validate-prompts
python -m assessment_agent.cli scenarios
```

Show the test result and the scenario output. The nine fixed acceptance scenarios include order lookup, out-of-scope refusal, cross-customer access, eligible and high-value refunds, missing details, duplicate refund idempotency, and budget exhaustion.

## 2. Order-support examples

```powershell
python -m assessment_agent.cli support "Where is order ORD-1001?" --customer CUST-001
python -m assessment_agent.cli support "Please refund $20 for ORD-1001." --customer CUST-001 --request-id demo-refund-20
python -m assessment_agent.cli support "Please refund $75 for ORD-1001." --customer CUST-001 --request-id demo-refund-75
python -m assessment_agent.cli support "Show me order ORD-2001." --customer CUST-001
python -m assessment_agent.cli support "Write me a poem about the moon." --customer CUST-001
```

Explain that the default payment mode creates an idempotent *demo record* only; it does not move money. The $75 example escalates and creates no refund mutation.

## 3. Prompt, tools, validation and traces

Open and briefly explain:

- `order_support_agent/prompts/versions/v1.md` through `v3.md`
- `order_support_agent/prompting.py` and `context.py`
- `order_support_agent/tools/registry.py`
- `order_support_agent/validation.py`
- `order_support_agent/models.py` and `budget.py`
- `traces/order_support_fixture.jsonl`, `traces/guardrails_fixture.jsonl`

Point out the five validation layers, permission roles, actor-hash trace fields, and refund idempotency.

## 4. Start the authenticated API

Set a long random `CUSTOMER_TOKEN_SECRET` and temporarily enable `ALLOW_DEV_TOKEN_ISSUER=true` in your local `.env`. Then:

```powershell
python -m assessment_agent.cli dev-token --customer CUST-001
python -m assessment_agent.cli serve
```

Use the token as `Authorization: Bearer <token>` for `POST /support/chat`; open `http://127.0.0.1:8000/docs` to show the API schema. Turn the local dev token issuer off after the demo. Do not record real API or payment secrets.

## 5. Run the assessor

With Docker Desktop running in Linux-container mode:

```powershell
docker build -t agent-capstone-sandbox:latest -f Dockerfile.sandbox .
python -m assessment_agent.cli assess --submission . --out reports/latest
```

Then open `reports/latest/assessment_report.json` and `assessment_report.md`. The report contains weighted criterion scores, evidence, remediation, provider panel mode and any human-review flag. To force a two-vendor grading run, configure both provider keys and add `--require-dual-panel`.

## 6. Optional integrations

- Enable local Ollama only after pulling the configured model and starting Ollama. For Compose, use the `local-model` profile and set `USE_OLLAMA=true`.
- Configure OpenAI/Anthropic keys to exercise the model wording router and independent assessment panel. Without keys, deterministic fallback remains active.
- Use Stripe test mode only after adding a valid test `payment_intent_id` to your own test order. Do not test live refunds on the synthetic demo orders.

## What to say about evidence

The included test suite and scenario report use deterministic fakes/synthetic records. They validate local application behavior without paid API calls. They do not prove live provider latency, billing, a live Stripe refund, or real Docker isolation on a machine where Docker has not been run. Show your own live traces only after you execute those optional integrations in your environment.
