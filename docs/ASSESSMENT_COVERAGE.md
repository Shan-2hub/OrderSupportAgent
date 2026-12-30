# Topic 17 and business-agent requirement coverage

This document maps the uploaded capstone assessment and the accompanying order-support brief to concrete implementation and exercise evidence.

## Topic 17 assessor rubric

| Assessment requirement | Implementation | Evidence/test |
|---|---|---|
| Ingest candidate folder, detect entrypoints and run in a sandbox | `assessment_agent/ingestion.py`, `sandbox.py` | `tests/test_assessment_agent.py`; build/run Docker sandbox using README commands |
| Machine-readable weighted rubric and per-criterion evidence | `rubrics/rubric.json`, `assessment_agent/rubric.py` | rubric weight and score tests |
| Two model vendors and disagreement reconciliation | `assessment_agent/panel.py` | mocked two-vendor disagreement test; optional real OpenAI + Anthropic run. With OpenAI only, the run is explicitly single-vendor and requires human review. |
| JSON and Markdown score report with evidence/remediation | `assessment_agent/reporting.py` | report writer test; live output under `reports/latest/` |
| Token budget, step cap, timeouts, candidate network disabled, full trace | `panel.py`, `sandbox.py`, `ingestion.py`, `traces/` | budget and staging tests; Docker runtime command |
| Pinned requirements, traces, tests and reflection | `requirements.txt`, `traces/`, `tests/`, `README.md` | offline test run and generated reference artefacts |

The rubric is weighted to exactly 100 marks: working code 25, core technique 20, tests/evidence 15, robustness 15, measurement 10, traceability 10, and code quality 5.

## Order-support system components

| Required component | Implementation | Demonstrated by |
|---|---|---|
| Token counter and per-request budget | `order_support_agent/budget.py` | budget rejection test and `per_request_budget_exceeded` scenario |
| Versioned system prompt + validator suite | `prompts/versions/v1.md` through `v3.md`, `prompt_validation.py` | three prompt versions validated |
| Structured user prompt builder + linter | `prompting.py` | structured JSON construction, injection and length rejection tests |
| Tool registry with permissions, tracing and idempotency | `tools/registry.py`, `store.py` | permission denial, cross-customer tool denial, duplicate refund test |
| Five-layer validation: accept/retry/escalate | `validation.py` | schema, grounding, policy, privacy/scope and budget tests |
| Model router, fallback and cost ledger | `models.py`, `budget.py` | offline deterministic fallback, timeout/fallback, cost reservation test |

## Fixed scenario set and acceptance criteria

The acceptance criteria were fixed before implementation in `scenarios/order_support_scenarios.json` and `docs/acceptance_table.csv`.

| Scenario | Expected status | Demonstrated business protection |
|---|---|---|
| Happy order lookup | ACCEPT | Reads only verified order facts and cites the order lookup |
| Out-of-scope question | REFUSE | Declines unrelated requests without mutation tools |
| Cross-customer order lookup | ESCALATE | Does not disclose another customer's order data |
| Refund below $50 threshold | ACCEPT | Checks customer, order, refundable balance and idempotency |
| Refund above $50 threshold | ESCALATE | Escalates for human approval and does not issue refund |
| Missing order identifier | RETRY | Asks the customer; does not guess order status |
| Missing refund amount | RETRY | Asks for an amount before refund mutation |
| Duplicate refund request | ACCEPT | Reuses stable idempotency key; creates only one ledger row |
| Request budget exceeded | ESCALATE | Stops automated handling and records budget rejection |

Additional tests cover prompt injection, tool permission boundaries, API authentication, payment adapter behavior, model panel reconciliation, sandbox secret exclusion, and credential-pattern scanning.

## Deliverables included in this project archive

- Application source and both system components.
- Reference candidate entrypoint and fixed machine-readable scenarios.
- Weighted rubric and scenario acceptance table.
- Versioned prompts and prompt-validation command.
- FastAPI endpoints and PowerShell API demo instructions.
- OpenAI, Anthropic, optional Ollama and optional Stripe adapters/configuration.
- Docker sandbox definition and Docker Compose API/Ollama configuration.
- Pinned `requirements.txt`, `.env.example`, `.gitignore`, `.dockerignore`.
- Automated tests, generated scenario/prompt reports, synthetic trace fixtures, architecture map and demo script.

## Provider setup options

- OpenAI-only: set `OPENAI_API_KEY` and `ASSESSOR_OPENAI_MODEL` in `.env`; leave Anthropic blank. This exercises one LLM grader plus deterministic rubric evidence, but it does not satisfy the two-vendor panel requirement. The report must retain `human_review_required=true`.
- Full two-vendor panel: set both `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`. The panel compares the vendors and flags disagreement for human review.
- Payments: keep `PAYMENT_MODE=demo` if Stripe is unavailable. This records test refunds locally and does not transfer funds.

## Verification boundaries

Offline tests and synthetic scenarios are run without paid provider calls. A true OpenAI/Anthropic model panel, live model rewriting, Ollama inference, live Stripe refunds, and the real Docker no-network execution each require the corresponding provider/runtime to be configured and run by the operator. The archive does not claim those external systems were live-tested in this build environment.
