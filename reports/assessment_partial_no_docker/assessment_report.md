# Agent Development Assessment Report

**Score:** 75.43 / 100
**Panel mode:** offline_deterministic
**Providers used:** offline deterministic evidence rules
**Two-vendor panel complete:** False
**Human review required:** True
**Provider metrics:** `{}`

## Execution summary

- Entry point: `candidate_order_support/agent.py`
- Sandbox: `unavailable`
- Exit code: `125`
- Duration: `0.000s`
- Scenarios: 0 / 0 passed

## Weighted rubric

| Criterion | Score | Ratio | Evidence | Remediation |
|---|---:|---:|---|---|
| Working code and ingestion | 12.50/25 | 50% | entrypoint_detected | Provide a detectable entrypoint and ensure it exits successfully in the no-network sandbox. |
| Correctness of core techniques | 20.00/20 | 100% | has_order_agent; has_prompt_versions; has_prompt_linter; has_tool_registry; has_five_layer_validation; has_model_router | No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current. |
| Testing and scenario evidence | 10.01/15 | 67% | has_tests; has_scenarios | Add deterministic tests and scenario coverage for normal, refusal, retry, escalation, idempotency and budget paths. |
| Robustness and guardrails | 11.25/15 | 75% | has_budget_guard; has_timeout_retry; has_idempotency | Add bounded timeouts/retries, token/cost checks, permission enforcement, idempotency and Docker network isolation. |
| Measurement and model routing | 6.67/10 | 67% | has_model_router; has_cost_ledger | Record provider routing, latency/token usage and cost-ledger entries; exercise a fallback path. |
| Traceability and auditability | 10.00/10 | 100% | has_trace_directory; has_tool_trace; has_assessment_report | No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current. |
| Code quality and secret hygiene | 5.00/5 | 100% | has_readme; has_requirements; has_env_example; no_secret_pattern | No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current. |

## Component checks

- [x] entrypoint_detected
- [x] has_tests
- [x] has_readme
- [x] has_requirements
- [x] has_rubric
- [x] has_order_agent
- [x] has_prompt_versions
- [x] has_prompt_linter
- [x] has_tool_registry
- [x] has_five_layer_validation
- [x] has_model_router
- [x] has_scenarios
- [x] has_acceptance_table
- [x] has_trace_directory
- [x] has_multi_model_panel
- [x] has_report_generator
- [x] has_sandbox_runner
- [x] has_env_example
- [x] has_api
- [x] has_budget_guard
- [x] has_timeout_retry
- [x] has_idempotency
- [ ] sandbox_network_none
- [x] has_cost_ledger
- [ ] provider_fallback_exercised
- [x] has_tool_trace
- [x] has_assessment_report
- [x] no_secret_pattern
- [ ] runtime_exit_code_zero

## Runtime output

```text

```

## Guardrails and limitations

Candidate execution did not run because the Docker sandbox was unavailable. The assessment is partial and based on static repository evidence; install Docker Desktop, build the sandbox image, and rerun before treating runtime criteria as verified. Topic 17 requires two independent vendors. With only an OpenAI key, this run uses OpenAI plus the deterministic evidence baseline; it is not a complete two-vendor panel and human review remains required. Without any provider key, the assessor uses deterministic evidence rules only. Stripe is optional: demo mode records simulated refunds and moves no money.
