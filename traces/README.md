# Trace artefacts

This folder contains structured JSONL event streams. The `*_fixture.jsonl` files below are **synthetic demonstration fixtures**, not live provider calls. Runtime traces are generated during execution and should be reviewed before sharing, even though prompt bodies and credentials are not intentionally logged.

- `order_support_fixture.jsonl`: request, tool, validation, router and completion events.
- `assessor_fixture.jsonl`: submission ingestion, isolated candidate execution and rubric grading events.
- `guardrails_fixture.jsonl`: token-budget rejection, tool permission denial and output quarantine.
- `cost_ledger_fixture.jsonl`: an explicitly synthetic offline-fallback ledger record.

Runtime JSONL files are ignored by Git by default. Keep only sanitized, synthetic evidence in a public submission archive.
