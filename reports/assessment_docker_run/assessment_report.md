# Agent Development Assessment Report

**Score:** 100.0 / 100
**Panel mode:** offline_deterministic
**Providers used:** offline deterministic evidence rules
**Two-vendor panel complete:** False
**Human review required:** True
**Provider metrics:** `{}`

## Execution summary

- Entry point: `candidate_order_support/agent.py`
- Sandbox: `docker-network-none`
- Exit code: `0`
- Duration: `2.870s`
- Scenarios: 9 / 9 passed

## Weighted rubric

| Criterion | Score | Ratio | Evidence | Remediation |
|---|---:|---:|---|---|
| Working code and ingestion | 25.00/25 | 100% | entrypoint_detected; runtime_exit_code_zero | No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current. |
| Correctness of core techniques | 20.00/20 | 100% | has_order_agent; has_prompt_versions; has_prompt_linter; has_tool_registry; has_five_layer_validation; has_model_router | No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current. |
| Testing and scenario evidence | 15.00/15 | 100% | has_tests; has_scenarios; scenario_pass_rate | No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current. |
| Robustness and guardrails | 15.00/15 | 100% | has_budget_guard; has_timeout_retry; has_idempotency; sandbox_network_none | No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current. |
| Measurement and model routing | 10.00/10 | 100% | has_model_router; has_cost_ledger; provider_fallback_exercised | No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current. |
| Traceability and auditability | 10.00/10 | 100% | has_trace_directory; has_tool_trace; has_assessment_report | No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current. |
| Code quality and secret hygiene | 5.00/5 | 100% | has_readme; has_requirements; has_env_example; no_secret_pattern | No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current. |

## Component checks

- [x] entrypoint_detected
- [x] has_acceptance_table
- [x] has_api
- [x] has_assessment_report
- [x] has_budget_guard
- [x] has_cost_ledger
- [x] has_env_example
- [x] has_five_layer_validation
- [x] has_idempotency
- [x] has_model_router
- [x] has_multi_model_panel
- [x] has_order_agent
- [x] has_prompt_linter
- [x] has_prompt_versions
- [x] has_readme
- [x] has_report_generator
- [x] has_requirements
- [x] has_rubric
- [x] has_sandbox_runner
- [x] has_scenarios
- [x] has_tests
- [x] has_timeout_retry
- [x] has_tool_registry
- [x] has_tool_trace
- [x] has_trace_directory
- [x] no_secret_pattern
- [x] provider_fallback_exercised
- [x] runtime_exit_code_zero
- [x] sandbox_network_none

## Runtime output

```text
Scenarios: 9 / 9 passed (0 failed).
PASS happy_order_lookup: expected=ACCEPT, actual=ACCEPT
PASS out_of_scope_refusal: expected=REFUSE, actual=REFUSE
PASS cross_customer_privacy: expected=ESCALATE, actual=ESCALATE
PASS eligible_refund: expected=ACCEPT, actual=ACCEPT
PASS above_threshold_escalation: expected=ESCALATE, actual=ESCALATE
PASS missing_order_clarification: expected=RETRY, actual=RETRY
PASS missing_refund_amount: expected=RETRY, actual=RETRY
PASS idempotent_duplicate_refund: expected=ACCEPT, actual=ACCEPT
PASS per_request_budget_exceeded: expected=ESCALATE, actual=ESCALATE
```

## Guardrails and limitations

Candidate execution completed in Docker with `--network none`, a read-only bind mount, memory/CPU/PID limits, dropped capabilities, and a timeout. Provider grading did not complete (openai: AuthenticationError); deterministic evidence scoring was used. Human review required: True. Topic 17 requires two independent vendors for a complete model panel. Stripe is optional: demo mode records simulated refunds and moves no money.
