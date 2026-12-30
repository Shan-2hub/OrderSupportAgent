"""Runnable reference candidate evaluated by the Topic 17 assessment agent."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from order_support_agent.scenarios import run_reference_scenarios


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the reference order-support scenarios")
    parser.add_argument("--json", action="store_true", help="emit machine-readable evidence")
    parser.add_argument("--scenario", default="all", choices=["all"])
    args = parser.parse_args()
    result = run_reference_scenarios()
    if args.json:
        print(json.dumps(result, sort_keys=True))
    else:
        print(f"Order Support scenarios: {result['passed']}/{result['scenario_count']} passed")
        for row in result["results"]:
            print(f"{'PASS' if row['passed'] else 'FAIL'} {row['scenario']}: expected={row['expected_status']} actual={row['actual_status']}")
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
