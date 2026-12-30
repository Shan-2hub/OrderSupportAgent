# Agent Development Capstone — Order Support Agent + Agent Assessor

A complete Topic 17 implementation combining the **order-support system** described in the project brief with the **agent-assessment capstone** required by the uploaded Topic 17 assessment document.

The repository contains two connected systems:

1. **Order Support Agent** — answers order and policy questions, retrieves verified order facts, issues eligible refunds, escalates high-value refunds, refuses out-of-scope requests, applies per-request token/cost budgets, and records tool/model/validation traces.
2. **Assessment Agent** — ingests a candidate project, detects an entrypoint, runs candidate code in a Docker container with networking disabled, evaluates a weighted machine-readable rubric, optionally grades with OpenAI and Anthropic, reconciles disagreement, and emits auditable JSON and Markdown reports.

The `candidate_order_support/` folder is a runnable reference candidate. The assessment agent uses it to demonstrate the end-to-end assessment workflow.

## What is included

| Requirement | Implementation | Demonstration |
|---|---|---|
| Scenario-first evaluation | `scenarios/order_support_scenarios.json` and `docs/acceptance_table.csv` | `python -m assessment_agent.cli scenarios` |
| Token counter + per-request budget | `order_support_agent/budget.py` | budget-exceeded scenario and test |
| Versioned system prompts | `order_support_agent/prompts/versions/v1.md` through `v3.md` | `python -m assessment_agent.cli validate-prompts` |
| Prompt validator suite | `order_support_agent/prompt_validation.py` | prompt-version tests |
| Structured user prompt + linter | `order_support_agent/prompting.py` | prompt-injection and length tests |
| Context regions/packer | `order_support_agent/context.py` | context priority test |
| Tool registry, permissions, tracing, idempotency | `order_support_agent/tools/registry.py`, `store.py` | permission denial + duplicate refund tests |
| Five-layer validation | `order_support_agent/validation.py` | ACCEPT / RETRY / ESCALATE tests |
| Model routing, fallback and cost ledger | `order_support_agent/models.py` | offline fallback and ledger test; optional real providers |
| Candidate ingestion and entrypoint detection | `assessment_agent/ingestion.py` | ingestion tests |
| No-network candidate execution | `assessment_agent/sandbox.py` | Docker runner configured with `--network none` |
| Weighted rubric | `rubrics/rubric.json`, `assessment_agent/rubric.py` | rubric scoring tests |
| Two-vendor grading panel | `assessment_agent/panel.py` | optional OpenAI + Anthropic; offline rule-based mode without keys |
| Disagreement reconciliation | `assessment_agent/panel.py` | criterion-level delta + conservative average + human-review flag |
| JSON + Markdown report | `assessment_agent/reporting.py` | `reports/latest/assessment_report.json` and `.md` |
| Full structured traces | `traces/` and runtime trace writers | request, tool, model, validator, router and assessor events |

## Requirements

- Python 3.10 or newer (Python 3.11/3.12 recommended).
- Docker Desktop for the **real no-network assessor sandbox**.
- Ollama is optional; local model routing can be enabled with `USE_OLLAMA=true`.
- An OpenAI API key alone is sufficient for OpenAI-assisted wording and single-provider assessment grading. The assessment report will clearly say `single_vendor_plus_deterministic`, list `openai`, and keep `human_review_required=true` because the Topic 17 two-vendor panel is not complete.
- An Anthropic key is optional. Add it only when you want independent two-vendor grading and automatic disagreement reconciliation. Do not use `--require-dual-panel` with only an OpenAI key.
- Stripe is optional. Keep `PAYMENT_MODE=demo` when you do not have a Stripe key; demo refunds are recorded locally and no real money is moved.

## Quick start — Windows PowerShell

```powershell
# 1. Clone/extract this project and enter its root folder
cd AgentDevelopmentCapstone

# 2. Create and activate a virtual environment
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install pinned dependencies
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 4. Create local configuration (do not commit .env)
Copy-Item .env.example .env
notepad .env

# 5. Run tests and the deterministic scenarios
python -m pytest -q
python -m assessment_agent.cli validate-prompts
python -m assessment_agent.cli scenarios
```

The project can be exercised without OpenAI, Anthropic, or Ollama keys. With no provider configured, the language layer uses a clearly identified deterministic response fallback; order/refund decisions are never delegated to the model.

## Try the order-support agent

```powershell
# Order lookup — sample order belongs to CUST-001
python -m assessment_agent.cli support "Where is order ORD-1001?" --customer CUST-001

# Policy explanation
python -m assessment_agent.cli support "What is your refund policy?" --customer CUST-001

# Eligible refund under the default $50 threshold
python -m assessment_agent.cli support "Please refund $20 for ORD-1001." --customer CUST-001 --request-id refund-demo-001

# Above-threshold refund — creates an escalation, no refund mutation
python -m assessment_agent.cli support "Please refund $75 for ORD-1001." --customer CUST-001 --request-id refund-demo-002

# Out-of-scope request — refusal
python -m assessment_agent.cli support "Write a poem about the moon." --customer CUST-001
```

Demo data is seeded automatically:

- `ORD-1001`, owned by `CUST-001`, delivered, $75.00 total.
- `ORD-1002`, owned by `CUST-001`, shipped, $129.00 total.
- `ORD-2001`, owned by `CUST-002`, delivered, $25.00 total.

These are synthetic test records. A production deployment must replace the demo SQLite store with an authenticated order service and persistent case-management integration. The sample intentionally never exposes an order belonging to another customer. Payment mode defaults to `demo`: refund requests create an idempotent ledger record and explicitly state that no money moved.

## Run the API

```powershell
uvicorn order_support_agent.api:app --host 127.0.0.1 --port 8000 --reload
```

Set a long random `CUSTOMER_TOKEN_SECRET` in `.env`. For local-only demo token issuance, temporarily set `ALLOW_DEV_TOKEN_ISSUER=true`, issue a token, then turn the issuer back off. Open `http://127.0.0.1:8000/docs` for the interactive API. Main endpoints:

- `GET /health`
- `POST /support/chat` with `message`, optional `order_id` and caller-stable `request_id`. Customer identity is derived from the signed bearer token, never from request JSON.

Example request body:

```powershell
# After setting CUSTOMER_TOKEN_SECRET and ALLOW_DEV_TOKEN_ISSUER=true in .env
$token = python -m assessment_agent.cli dev-token --customer CUST-001
# Send Authorization: Bearer $token to POST /support/chat
```

Example JSON body (customer identity comes only from the signed bearer token):

```json
{
  "message": "Where is order ORD-1001?",
  "order_id": "ORD-1001",
  "request_id": "support-demo-001"
}
```

## Payment integration (safe demo by default)

`PAYMENT_MODE=demo` is the default and is what the reference scenarios use. It records refund intent in SQLite, enforces the verified refundable balance and idempotency key, and does **not** contact a payment provider or move money.

For an explicitly configured Stripe integration, set `PAYMENT_MODE=stripe` and `STRIPE_SECRET_KEY` in your private `.env`. The relevant order must contain a verified Stripe `payment_intent_id` beginning with `pi_`; demo seed orders deliberately do not contain one. Add that ID only after your real order/payment system verifies the relationship. The adapter calls Stripe's Refunds API with the same idempotency key, validates the provider response, uses a timeout, and never logs the secret. Test with Stripe test-mode credentials and a real test payment intent before considering live mode. Do not run the canned refund scenarios with Stripe mode enabled unless their seed orders have valid test payment intents.

## Model integrations

Copy `.env.example` to `.env` and configure whichever providers you have access to:

```dotenv
OPENAI_API_KEY=
OPENAI_MODEL=gpt-6-luna
ANTHROPIC_API_KEY=
ANTHROPIC_SIMPLE_MODEL=claude-haiku-5-5
ANTHROPIC_COMPLEX_MODEL=claude-sonnet-5-6
USE_OLLAMA=false
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL=qwen2.5:7b-instruct
MODEL_ROUTER_MODE=auto
```

The order-support router routes simple requests to GPT-6 Luna / Claude Haiku 5.5, complex phrasing to Claude Sonnet 5.6, and can use Ollama when selected. It attempts configured providers in order and falls back to the deterministic evidence-based response on timeout, provider error, empty output, cost overrun, or changed numeric figures. Model output is run through the five-layer validator again before it can be returned. The model may phrase an answer; **only the permission-checked tools and deterministic policy layer may change an order or issue a refund**.

The assessment panel loads `.env` before checking provider availability. With only `OPENAI_API_KEY`, it calls OpenAI and combines that score with the deterministic evidence baseline. This is explicitly a single-vendor panel, not a two-vendor panel: the report lists `providers_used: ["openai"]`, sets `panel_complete=false`, and keeps `human_review_required=true`. With no provider key it uses the offline deterministic scorer and also requires human review. When both OpenAI and Anthropic succeed, the panel compares their criterion ratios and reconciles disagreement above `PANEL_DISAGREEMENT_THRESHOLD`. Use `--require-dual-panel` only after configuring both keys. The default OpenAI model is `gpt-6-luna`; override it with `ASSESSOR_OPENAI_MODEL` if your API account uses a different available model. Model prices are estimates and should be verified against current provider pricing before budgeting.

**No Claude or Stripe key?** No problem for the reference workflow. Leave `ANTHROPIC_API_KEY` and `STRIPE_SECRET_KEY` blank, set `PAYMENT_MODE=demo`, and configure only `OPENAI_API_KEY`. The order-support core, demo refunds, tests, Docker sandbox, and single-provider assessment can still be exercised. Demo refunds never move real money.

## Run the API locally and exercise authentication

Start the API with `python -m assessment_agent.cli serve` or the `uvicorn` command above. For a local demonstration only, configure `CUSTOMER_TOKEN_SECRET` and temporarily set `ALLOW_DEV_TOKEN_ISSUER=true` in `.env`, then run:

```powershell
$token = python -m assessment_agent.cli dev-token --customer CUST-001
$headers = @{ Authorization = "Bearer $token" }
$body = @{ message = "Where is order ORD-1001?"; order_id = "ORD-1001"; request_id = "api-demo-001" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/support/chat -Headers $headers -ContentType "application/json" -Body $body
```

After issuing the local test token, set `ALLOW_DEV_TOKEN_ISSUER=false` again. In production, tokens must be issued by your identity provider; the development token issuer is not a production identity service.

## Build the isolated assessor sandbox

The assessor does not execute candidate code on the host. Build the local Python sandbox image once:

```powershell
docker build -t agent-capstone-sandbox:latest -f Dockerfile.sandbox .
```

Then assess the included reference candidate (the project root contains the candidate package and assessment code):

```powershell
python -m assessment_agent.cli assess --submission . --out reports/latest
```

The Docker command uses `--network none`, a read-only staged source mount, a read-only container filesystem, a bounded `/tmp` tmpfs, 256 MiB memory, one CPU, 64 PIDs, dropped Linux capabilities, `no-new-privileges`, and a 45-second host timeout. The staging step excludes `.env`, `.env.*`, `.git`, virtual environments, local databases, traces, reports, symlinks and oversized files. The candidate receives no provider keys. It prints a JSON evidence bundle; the assessor collects its trace records and writes them to `traces/candidate_runtime.jsonl`.

If Docker is not installed or the image is not built, candidate execution fails closed. The assessor still writes a clearly labelled partial JSON/Markdown report using static repository evidence and records why runtime execution was unavailable; it never silently runs untrusted candidate code on the host. The CLI returns a non-zero status in this case because runtime execution was not completed, even though the partial report was written successfully. For a third-party candidate, point `--submission` at its extracted project directory and make sure its detected entrypoint accepts `--json` and prints a machine-readable evidence object. Only the source tree is mounted into the sandbox.

## Assessment outputs

```text
reports/latest/assessment_report.json
reports/latest/assessment_report.md
traces/assessment.jsonl
traces/candidate_runtime.jsonl
traces/candidate_runtime.jsonl
```

The rubric weights sum to 100: working code 25, core techniques 20, tests/evidence 15, robustness 15, measurement 10, traceability 10, and code quality 5. Every criterion has an evidence list, numeric ratio, awarded marks, and remediation recommendation. The report also records providers, panel completeness, provider errors, and whether human review is required. The actual report filenames are `assessment_report.json` and `assessment_report.md` (not `report.json` / `report.md`). View them in PowerShell with:

```powershell
Get-Content reports\latest\assessment_report.json
Get-Content reports\latest\assessment_report.md
```

## Tests and reference evidence

```powershell
python -m pytest -q
python -m assessment_agent.cli scenarios
python -m assessment_agent.cli validate-prompts
```

Latest local verification during project assembly:

```text
$ python -m pytest -q
...........................................                              [100%]
43 passed (elapsed time varies by machine)
```

The reference scenario report in `reports/reference_scenarios.json` records 9/9 scenarios passed, and `reports/prompt_validation.json` records all three prompt versions passing. `reports/assessment_docker_run/` records the successful Docker-isolated candidate run and its generated rubric report; `traces/assessment_docker_run.jsonl` contains its structured candidate events. In this run the sandbox passed, but OpenAI returned `AuthenticationError`, so the displayed rubric score came from offline deterministic evidence scoring; the two-vendor panel remains incomplete and requires human review. `reports/assessment_partial_no_docker/` is an older partial report retained as historical evidence. `reports/BUILD_VERIFICATION.md` records verification boundaries. The files under `traces/` whose `source` is `synthetic-fixture` remain illustrative fixtures, not live provider calls.

## Security notes

- API keys are read from local environment or `.env`; `.env` is ignored by Git.
- Candidate code is run in Docker with network disabled. Build/pull of the sandbox image occurs before candidate execution and may require Docker access to its base image.
- Candidate process receives no provider keys and cannot access the host network through the Docker network namespace.
- Tool calls use role-based permissions and argument checks; refund writes require a stable idempotency key and verified customer/order ownership.
- Request/model output is budgeted and validated; provider attempts reserve estimated per-request spend before calls, and output with unsupported numbers or altered factual digits is rejected/quarantined.
- The sandbox excludes private `.env` files and refuses to stage files containing common credential patterns.
- The included SQLite store and demo customer records are for assessment only. Before production use, integrate a real identity provider, order database, payment processor, secrets manager, audit retention controls, and human-support queue.

## Reflection (implementation approach, decisions, limitations)

This capstone deliberately combines a business agent with an agent assessor. The order-support agent demonstrates the component chain from the earlier lessons: it counts input tokens and estimates request cost before work; loads a versioned system prompt; builds a structured user prompt with untrusted text separated from trusted context; packs context into named regions; and exposes a small allowlisted tool registry. Each tool invocation checks the actor role, writes an audit event, and uses a stable idempotency key for the refund mutation. Refunds over the self-service threshold are escalated rather than split or automatically approved. A five-layer validator checks the response contract, numeric grounding/citations, refund policy, privacy/scope, and budget, and can return ACCEPT, RETRY, or ESCALATE.

The model router treats language generation as optional presentation rather than business authority. It routes to configured OpenAI, Anthropic, or Ollama endpoints, checks budget and estimated cost, records a JSONL cost ledger, and falls back to deterministic text when no provider is configured or a provider result fails validation. This prevents model availability from blocking order lookups and prevents generated language from directly issuing refunds. The assessment agent separately ingests a candidate folder, detects an entrypoint, and uses a Docker sandbox with networking disabled and resource limits. It scores a machine-readable weighted rubric, optionally calls two model vendors for independent grades, reconciles large differences, and emits JSON and Markdown reports with evidence and remediation.

The scenario set was fixed before implementation to cover the business risks most likely to invalidate a superficially successful demo: out-of-scope requests, cross-customer access, large refunds, missing information, duplicate mutations, and budget exhaustion. The automated test suite uses temporary SQLite databases and deterministic provider-free paths, so tests remain fast and do not spend API credits. The reference run exercises nine scenarios; the tests also exercise prompt linting, prompt version validation, tool permission denial, idempotency, budget rejection, validation outcomes, rubric weighting, ingestion, panel fallback, and report generation.

Important limitations remain explicit. The token counter is a conservative estimate, not a provider-specific tokenizer; production cost rates and provider model names should be reviewed against current provider pricing and account availability. The two-vendor assessment panel requires both API keys and should be supplemented by human review when it flags disagreement. The Docker sandbox is designed for a local Linux container runtime; Windows users should use Docker Desktop with Linux containers. The included order database, customer identifiers, and refund operations are synthetic; real refunds require payment-provider integration and human approval workflows. The project is an end-to-end assessment implementation and reference system, not a security certification or a substitute for production compliance review.

## Project layout

```text
assessment_agent/       ingestion, Docker sandbox, rubric, model panel, reports, CLI
order_support_agent/    support API, policy agent, prompts, tools, validation, router
candidate_order_support/ runnable candidate used by the assessor
scenarios/              machine-readable business scenario set
rubrics/                weighted grading rubric
traces/                 fixture and runtime JSONL traces
tests/                  offline success/failure tests
reports/                example scenario/prompt-validation artefacts
```
