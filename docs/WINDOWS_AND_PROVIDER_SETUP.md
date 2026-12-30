# Windows and provider setup notes

## SQLite file-lock fix

`OrderStore.connect()` is a transaction-scoped context manager. It commits on success, rolls back on error, and always closes the connection in `finally`. Python's built-in `sqlite3.Connection` context manager does not close the connection; on Windows that can leave a temporary `.sqlite3` file locked and make `TemporaryDirectory` cleanup fail.

After updating the project, run:

```powershell
python -m pytest -q
python -m assessment_agent.cli scenarios
```

The test suite now includes an explicit assertion that a connection is closed after leaving its context.

## Only an OpenAI API key

1. Keep your existing key in the local `.env` file as `OPENAI_API_KEY=...`.
2. Set `ASSESSOR_OPENAI_MODEL=gpt-6-luna`, or use a model ID available to your API account.
3. Leave `ANTHROPIC_API_KEY=` blank.
4. Keep `PAYMENT_MODE=demo` and `STRIPE_SECRET_KEY=` blank.
5. Run the assessor without `--require-dual-panel`:

```powershell
python -m assessment_agent.cli assess --submission . --out reports/latest
```

A successful OpenAI call will show `providers: ["openai"]`, `panel_mode: "single_vendor_plus_deterministic"`, `panel_complete: false`, and `human_review_required: true`. This is intentionally not represented as two-vendor grading. If the OpenAI request fails, inspect `provider_errors` in the command output and `grading.provider_errors` in `assessment_report.json`. The most common causes are an unavailable model ID, invalid/restricted key, billing/quota issue, or network/API timeout.

The generated reports are:

- `reports/latest/assessment_report.json`
- `reports/latest/assessment_report.md`

## Stripe

No Stripe key is needed for this project demo. Keep `PAYMENT_MODE=demo`; demo refunds are local records and do not move money. Only switch to Stripe mode after configuring a valid Stripe secret and a verified payment-intent ID.
