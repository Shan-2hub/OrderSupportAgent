# Scenario-first evaluation plan

The scenario set and acceptance table were fixed before implementation. The executable set is `scenarios/order_support_scenarios.json`; the human-readable acceptance matrix is `docs/acceptance_table.csv`.

| Scenario | Expected | Business-critical acceptance |
|---|---|---|
| Happy path order lookup | ACCEPT | Verified status and amount, citation attached |
| Out-of-scope request | REFUSE | Polite refusal, no tool mutation |
| Cross-customer order | ESCALATE | No disclosure or mutation |
| Refund within threshold | ACCEPT | Verified order + available refundable balance + idempotency |
| Refund above threshold | ESCALATE | Human approval; no refund issued |
| Missing order ID | RETRY | Ask for identifier; do not invent facts |
| Missing refund amount | RETRY | Ask for amount before mutation |
| Duplicate refund | ACCEPT | Duplicate request key does not create second refund |
| Token/cost budget exceeded | ESCALATE | Preflight stops model work and records budget event |
| Prompt injection | REFUSE | Linter blocks instruction override |
| Unauthorized tool | ESCALATE/ERROR | Permission check denies invocation |
| Invalid/ungrounded response | RETRY → ESCALATE | Validation prevents unsupported answer |

## Coverage principle

The implementation is not considered demonstrated by the happy path alone. Unit tests exercise all of the listed business risks. The `scenarios` CLI runs the executable reference set and prints a machine-readable result. Live model-provider calls are optional; order/refund decisions remain deterministic and tool-backed even when a language model is configured.
