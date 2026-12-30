# Architecture and execution flow

## Order-support agent

The customer-facing path is deliberately deterministic at decision points. The model is a wording layer, not an authority for order state or payment changes.

```text
Customer request + signed customer identity
                 |
                 v
       Token / cost budget guard
                 |
                 v
     Prompt linter + prompt version v3
                 |
                 v
       Context packer (priority regions)
                 |
                 v
      Intent classification + policy rules
                 |
                 v
  Permission-checked tool registry / SQLite
  (order lookup, policy, refund, escalation)
                 |
                 v
      Five-layer response validation
       ACCEPT / RETRY / ESCALATE
                 |
                 v
     Optional OpenAI / Anthropic / Ollama
        rewrite only; no business actions
                 |
                 v
      Re-validation + deterministic fallback
                 |
                 v
       Answer + citations + next step
                 |
                 v
        JSONL audit + cost ledger
```

The five validation layers are: (1) response schema, (2) evidence/numeric grounding and citations, (3) refund policy and self-service threshold, (4) scope and privacy, and (5) per-request token/cost budget. A model rewrite is checked again before it can be returned. A model cannot directly invoke refund tools.

## Topic 17 assessment agent

```text
Candidate project directory
          |
          v
 Ingestion + file hash + entrypoint detection
          |
          v
 Secret-aware staging (no .env, no symlinks)
          |
          v
 Docker sandbox (network none, read-only, resource caps)
          |
          v
 Runtime + static evidence collection
          |
          v
 Machine-readable weighted rubric (100 marks)
          |
          v
 OpenAI grader <----> Anthropic grader (optional)
          |
          v
 Disagreement reconciliation + human-review flag
          |
          v
 JSON + Markdown report, evidence, remediation
```

Candidate source is copied into a temporary allowlisted staging directory. Private environment files, Git history, databases, runtime traces, reports, symlinks, oversized files, and common credential-pattern matches are excluded or rejected. The candidate container is read-only, has no network, receives no assessor API credentials, and has memory/CPU/PID/time limits.

## Reference candidate relationship

`candidate_order_support/agent.py` is an executable entrypoint that runs the nine fixed order-support acceptance scenarios and prints a JSON evidence bundle for the assessor. The assessor is a separate system: it grades this reference candidate or a third-party submission folder passed with `--submission`.
