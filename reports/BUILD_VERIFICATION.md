# Build verification record

Assembly verification date: 2026-12-30.

## Verified in this environment

- `python -m pytest -q`: **45 tests passed**, including OpenAI request compatibility and offline-test isolation.
- `python -m compileall -q assessment_agent order_support_agent candidate_order_support`: passed.
- `python -m assessment_agent.cli validate-prompts`: all 3 prompt versions passed.
- `python -m assessment_agent.cli scenarios`: 9 scenarios passed, 0 failed.
- `python candidate_order_support/agent.py --json`: reference candidate ran locally and reported 9/9 scenarios passed.
- Exponential backoff, retry exhaustion logging, timeout configuration, and hard tool-step limits are implemented and covered by tests.
- Static ingestion detected `candidate_order_support/agent.py`; credential-pattern scan result: no known credential pattern detected.
- User subsequently built `agent-capstone-sandbox:latest` successfully with Docker Desktop and ran the assessor. The generated report records `docker-network-none`, exit code 0, and 9/9 candidate scenarios passed. A copy of the report is saved under `assessment_docker_run/`, with 46 candidate trace events in `../traces/assessment_docker_run.jsonl`. The earlier `assessment_partial_no_docker/` report remains historical.
- The latest rubric score is 95.62/100 in `single_vendor_plus_deterministic` mode. OpenAI model `gpt-6-luna` successfully graded all seven criteria; latency was about 11.5 seconds and no provider errors were reported. The second vendor remains absent, so this is not a complete two-vendor panel and human review is required.
- Stripe error handling now distinguishes definite 4xx provider rejection from ambiguous 5xx/network outcomes; ambiguous outcomes retain the refund reservation for manual reconciliation.

## Remaining integration limitations

- OpenAI grading is live-verified for the latest run. The OpenAI request compatibility issues found during setup (unsupported `max_tokens` and `temperature=0` parameters) were corrected. Do not include the key in the repository or share it in chat.
- Anthropic and Ollama are not configured. Topic 17's two-vendor panel therefore remains incomplete and requires human review.
- No Stripe account, secret, or real/test payment intent was configured. Stripe request construction, idempotency header, response validation, 4xx/5xx classification, reservation/release behavior, and uncertainty handling are covered with mocked HTTP tests. Default `PAYMENT_MODE=demo` does not move money.
- The build environment had no network access for installing packages. Tests ran against packages preinstalled in the assembly environment; the archive includes pinned direct dependencies in `requirements.txt` for reproducible local installation.

## Follow-up fixes included

- `OrderStore.connect()` is now a transaction-scoped context manager that always closes SQLite handles. This addresses Windows `PermissionError [WinError 32]` when temporary scenario databases are removed.
- The assessment panel explicitly loads `.env` before checking provider keys. The Docker candidate sandbox still never receives the key.
- Automated tests disable local `.env` loading by default to prevent accidental live provider calls; the dedicated dotenv test uses a mocked provider.
- CLI output now reports `panel_mode`, `panel_complete`, and `provider_errors`; one provider cannot be mistaken for a complete two-vendor panel.
- A single-provider or offline-only grade sets `human_review_required=true`. Keep `PAYMENT_MODE=demo` when Stripe is not configured.

## Reference artifacts

- `reference_scenarios.json`: actual deterministic local scenario output and trace records (synthetic orders), 9/9 passed.
- `reference_candidate_output.json`: machine-readable output from the included reference candidate entrypoint, 9/9 passed.
- `prompt_validation.json`: semantic checks for v1, v2 and v3 system prompts, all passed.
- `assessment_partial_no_docker/assessment_report.json` and `.md`: partial static-evidence assessment output. It correctly records sandbox execution as unavailable; do not treat its runtime criteria as verified.
- `../traces/*_fixture.jsonl`: synthetic trace-shape examples, not live provider evidence.
