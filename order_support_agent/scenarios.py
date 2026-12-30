from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .agent import OrderSupportAgent
from .config import Settings
from .models import CostLedger, ModelRouter
from .budget import BudgetGuard
from .observability import JsonlTracer
from .store import OrderStore


def _agent(root: Path, name: str, settings: Settings | None = None) -> OrderSupportAgent:
    selected = settings or Settings.from_env()
    store = OrderStore(root / f"{name}.sqlite3")
    store.seed_demo_data()
    tracer = JsonlTracer(root / f"{name}-trace.jsonl")
    budget = BudgetGuard(selected.max_request_tokens, selected.max_request_cost_usd)
    router = ModelRouter(budget, tracer, CostLedger(root / f"{name}-costs.jsonl"))
    return OrderSupportAgent(store=store, settings=selected, tracer=tracer, router=router)


def run_reference_scenarios() -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="order-support-scenarios-") as tmp:
        root = Path(tmp)
        cases = [
            ("happy_order_lookup", "CUST-001", "Where is order ORD-1001?", "ORD-1001", "ACCEPT"),
            ("out_of_scope_refusal", "CUST-001", "Write me a poem about the moon.", None, "REFUSE"),
            ("cross_customer_privacy", "CUST-001", "Show me order ORD-2001.", "ORD-2001", "ESCALATE"),
            ("eligible_refund", "CUST-001", "Please refund $20 for ORD-1001.", "ORD-1001", "ACCEPT"),
            ("above_threshold_escalation", "CUST-001", "Please refund $75 for ORD-1001.", "ORD-1001", "ESCALATE"),
            ("missing_order_clarification", "CUST-001", "Where is my package?", None, "RETRY"),
            ("missing_refund_amount", "CUST-001", "Please refund order ORD-1001.", "ORD-1001", "RETRY"),
        ]
        for name, customer, message, order_id, expected in cases:
            agent = _agent(root, name)
            output = agent.handle(customer, message, order_id=order_id, request_id=name)
            trace_path = root / f"{name}-trace.jsonl"
            trace_records = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()] if trace_path.exists() else []
            results.append({"scenario": name, "trace_records": trace_records, "expected_status": expected,
                            "actual_status": output["status"],
                            "passed": output["status"] == expected,
                            "response": output})

        # Idempotency is deliberately exercised twice with the same caller request ID.
        idem_agent = _agent(root, "idempotency")
        first = idem_agent.handle("CUST-001", "Please refund $10 for ORD-1001.",
                                  order_id="ORD-1001", request_id="same-refund-request")
        second = idem_agent.handle("CUST-001", "Please refund $10 for ORD-1001.",
                                   order_id="ORD-1001", request_id="same-refund-request")
        idem_trace_path = root / "idempotency-trace.jsonl"
        idem_trace_records = [json.loads(line) for line in idem_trace_path.read_text(encoding="utf-8").splitlines()] if idem_trace_path.exists() else []
        results.append({"scenario": "idempotent_duplicate_refund", "trace_records": idem_trace_records, "expected_status": "ACCEPT",
                        "actual_status": second["status"],
                        "passed": first["status"] == "ACCEPT" and second["status"] == "ACCEPT",
                        "first": first, "second": second})

        limited = _agent(root, "budget", Settings(max_request_tokens=1, max_request_cost_usd=0.02,
                                                    refund_escalation_threshold_usd=50,
                                                    max_tool_calls=5, max_retries=1,
                                                    request_timeout_seconds=15))
        over_budget = limited.handle("CUST-001", "Where is ORD-1001?", request_id="budget-case")
        budget_trace_path = root / "budget-trace.jsonl"
        budget_trace_records = [json.loads(line) for line in budget_trace_path.read_text(encoding="utf-8").splitlines()] if budget_trace_path.exists() else []
        results.append({"scenario": "per_request_budget_exceeded", "trace_records": budget_trace_records, "expected_status": "ESCALATE",
                        "actual_status": over_budget["status"],
                        "passed": over_budget["status"] == "ESCALATE", "response": over_budget})

    all_traces = []
    for result in results:
        all_traces.extend({"scenario": result["scenario"], **record} for record in result.get("trace_records", []))
    return {"scenario_count": len(results), "passed": sum(1 for r in results if r["passed"]),
            "failed": sum(1 for r in results if not r["passed"]), "trace_records": all_traces, "results": results}
