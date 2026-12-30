# Agent Development Assessment Report

**Score:** 95.62 / 100
**Panel mode:** single_vendor_plus_deterministic
**Providers used:** openai
**Two-vendor panel complete:** False
**Human review required:** True
**Provider metrics:** `{"openai": {"criteria_returned": 7, "estimated_input_tokens": 850, "latency_ms": 11476.77, "model": "gpt-6-luna"}}`

## Execution summary

- Entry point: `candidate_order_support/agent.py`
- Sandbox: `docker-network-none`
- Exit code: `0`
- Duration: `1.807s`
- Scenarios: 9 / 9 passed

## Weighted rubric

| Criterion | Score | Ratio | Evidence | Remediation |
|---|---:|---:|---|---|
| Working code and ingestion | 25.00/25 | 100% | openai: Entrypoint was detected.; openai: Runtime exit code was zero in the no-network sandbox.; openai: Runtime did not time out. | openai:  |
| Correctness of core techniques | 20.00/20 | 100% | openai: Order agent, prompt versions, prompt linter, tool registry, five-layer validation, and model router are reported present.; openai: Nine scenarios passed. | openai:  |
| Testing and scenario evidence | 13.12/15 | 88% | openai: Tests and scenarios are present; five test files and nine scenarios are reported.; openai: All nine scenarios passed.; openai: The evidence does not identify which scenarios cover happy paths versus adverse paths. | openai: Report scenario names or categories showing coverage of both happy and adverse paths. |
| Robustness and guardrails | 13.50/15 | 90% | openai: Budget guard, timeout/retry handling, idempotency, and no-network sandbox isolation are reported.; openai: The evidence does not establish permission checks. | openai: Provide evidence that permission checks are implemented and exercised. |
| Measurement and model routing | 10.00/10 | 100% | openai: Model router and cost ledger are reported present.; openai: Provider fallback is reported exercised. | openai:  |
| Traceability and auditability | 10.00/10 | 100% | openai: Trace directory, tool traces, and assessment report are reported present. | openai:  |
| Code quality and secret hygiene | 4.00/5 | 80% | openai: README, requirements file, and environment example are present.; openai: No secret pattern was found in Python files.; openai: Evidence does not establish that dependencies are pinned or that modules are readable. | openai: Provide evidence of pinned dependency versions and module readability, such as dependency pins and a code-quality review. |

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

Candidate execution completed in Docker with `--network none`, a read-only bind mount, memory/CPU/PID limits, dropped capabilities, and a timeout. Only openai completed; this is not the required two-vendor panel. Human review required: True. Topic 17 requires two independent vendors for a complete model panel. Stripe is optional: demo mode records simulated refunds and moves no money.
