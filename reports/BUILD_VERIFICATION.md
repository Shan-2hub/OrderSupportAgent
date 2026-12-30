# Build verification record

Assembly verification date: 2026-12-30.

## Verified in this environment

- `python -m pytest -q`: **42 tests passed** after the Windows SQLite connection lifecycle fix, retry/step guard, and OpenAI-only panel configuration fixes.
- `python -m compileall -q assessment_agent order_support_agent candidate_order_support`: passed.
- `python -m assessment_agent.cli validate-prompts`: all 3 prompt versions passed.
- `python -m assessment_agent.cli scenarios`: 9 scenarios passed, 0 failed.
- `python candidate_order_support/agent.py --json`: reference candidate ran locally and reported 9/9 scenarios passed.
- Exponential backoff, retry exhaustion logging, timeout configuration, and hard tool-step limits are implemented and covered by tests.
- Static ingestion detected `candidate_order_support/agent.py`; credential-pattern scan result: no known credential pattern detected.
- Assessor report writer emitted JSON and Markdown. A partial assessment report is included under `reports/assessment_partial_no_docker/` because Docker was not installed here.
- Stripe error handling now distinguishes definite 4xx provider rejection from ambiguous 5xx/network outcomes; ambiguous outcomes retain the refund reservation for manual reconciliation.

## Not live-verified in this environment

- Docker was not installed in the assembly environment, so the real Docker `--network none` candidate execution was not run. The sandbox command, safe staging, and fail-closed behavior are implemented and covered with mocked tests. Install Docker Desktop (Linux containers), build `agent-capstone-sandbox:latest`, then run the assessor command in the README to verify real isolation.
- An OpenAI key is present in the operator `.env`, but no live paid model call was made during verification. Anthropic and Ollama are not live-configured. The assessor loads the operator's `.env`; with only OpenAI configured it uses an explicitly marked single-vendor-plus-deterministic mode and requires human review because the required second vendor is absent. Deterministic fallback and mocked panel reconciliation are covered by tests.
- No Stripe account, secret, or real/test payment intent was configured. Stripe request construction, idempotency header, response validation, 4xx/5xx classification, reservation/release behavior, and uncertainty handling are covered with mocked HTTP tests. Default `PAYMENT_MODE=demo` does not move money.
- The build environment had no network access for installing packages. Tests ran against packages preinstalled in the assembly environment; the archive includes pinned direct dependencies in `requirements.txt` for reproducible local installation.

## Follow-up fixes included

- `OrderStore.connect()` is now a transaction-scoped context manager that always closes SQLite handles. This addresses Windows `PermissionError [WinError 32]` when temporary scenario databases are removed.
- The assessment panel explicitly loads `.env` before checking provider keys. The Docker candidate sandbox still never receives the key.
- CLI output now reports `panel_mode`, `panel_complete`, and `provider_errors`; one provider cannot be mistaken for a complete two-vendor panel.
- A single-provider or offline-only grade sets `human_review_required=true`. Keep `PAYMENT_MODE=demo` when Stripe is not configured.

## Reference artifacts

- `reference_scenarios.json`: actual deterministic local scenario output and trace records (synthetic orders), 9/9 passed.
- `reference_candidate_output.json`: machine-readable output from the included reference candidate entrypoint, 9/9 passed.
- `prompt_validation.json`: semantic checks for v1, v2 and v3 system prompts, all passed.
- `assessment_partial_no_docker/assessment_report.json` and `.md`: partial static-evidence assessment output. It correctly records sandbox execution as unavailable; do not treat its runtime criteria as verified.
- `../traces/*_fixture.jsonl`: synthetic trace-shape examples, not live provider evidence.
