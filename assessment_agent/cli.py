from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from order_support_agent.agent import OrderSupportAgent
from order_support_agent.prompt_validation import validate_prompt_versions
from order_support_agent.scenarios import run_reference_scenarios
from order_support_agent.store import OrderStore
from order_support_agent.customer_auth import dev_token, CustomerAuthError
from .assessor import assess
from .sandbox import SandboxError


def main() -> int:
    parser = argparse.ArgumentParser(prog="agent-capstone", description="Topic 17 assessment agent and order-support reference agent")
    sub = parser.add_subparsers(dest="command", required=True)

    support = sub.add_parser("support", help="run one order-support request")
    support.add_argument("message")
    support.add_argument("--customer", default="CUST-001")
    support.add_argument("--order", default=None)
    support.add_argument("--request-id", default=None)

    sub.add_parser("scenarios", help="run the complete order-support acceptance scenario set")
    sub.add_parser("validate-prompts", help="validate all versioned system prompts")

    token = sub.add_parser("dev-token", help="issue a local test customer token (requires ALLOW_DEV_TOKEN_ISSUER=true)")
    token.add_argument("--customer", required=True)
    token.add_argument("--ttl", type=int, default=3600)

    evaluation = sub.add_parser("assess", help="run a candidate in the no-network Docker sandbox and grade it")
    evaluation.add_argument("--submission", default=".")
    evaluation.add_argument("--out", default="reports/latest")
    evaluation.add_argument("--require-dual-panel", action="store_true")

    serve = sub.add_parser("serve", help="serve the order-support FastAPI app")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", default=8000, type=int)

    args = parser.parse_args()
    try:
        if args.command == "support":
            result = OrderSupportAgent().handle(args.customer, args.message,
                                                order_id=args.order, request_id=args.request_id)
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "scenarios":
            result = run_reference_scenarios()
            print(json.dumps(result, indent=2))
            return 0 if result["failed"] == 0 else 1
        if args.command == "validate-prompts":
            result = validate_prompt_versions()
            print(json.dumps(result, indent=2))
            return 0 if result["passed"] else 1
        if args.command == "dev-token":
            print(dev_token(args.customer, args.ttl))
            return 0
        if args.command == "assess":
            result = assess(args.submission, args.out, require_dual_panel=args.require_dual_panel)
            grading = result["grading"]
            print(json.dumps({
                "score": grading["total_score"],
                "out": str(args.out),
                "providers": grading["providers_used"],
                "panel_mode": grading["mode"],
                "panel_complete": grading.get("panel_complete", len(grading["providers_used"]) == 2),
                "provider_errors": grading.get("provider_errors", {}),
                "human_review_required": grading["human_review_required"],
            }, indent=2))
            return 0 if result["runtime"].get("exit_code") == 0 else 1
        if args.command == "serve":
            import uvicorn
            uvicorn.run("order_support_agent.api:app", host=args.host, port=args.port, reload=False)
            return 0
    except (ValueError, RuntimeError, OSError, SandboxError, CustomerAuthError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
