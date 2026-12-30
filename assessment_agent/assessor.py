from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .ingestion import collect_static_evidence, ingest_submission
from .panel import MultiModelPanel
from .reporting import write_reports
from .rubric import RubricEngine
from .sandbox import DockerSandbox, SandboxError
from order_support_agent.observability import JsonlTracer


def assess(submission: str | Path, output_dir: str | Path = "reports/latest",
           sandbox: Any | None = None, require_dual_panel: bool = False) -> dict[str, Any]:
    ingestion = ingest_submission(submission)
    tracer = JsonlTracer(Path(ingestion.root) / "traces/assessment.jsonl")
    tracer.emit("assessment_ingestion_started", submission_root=ingestion.root)
    entry = ingestion.entrypoint
    if entry is None:
        runtime_dict = {"exit_code": 2, "stdout": "", "stderr": "No entrypoint detected.",
                        "duration_seconds": 0, "timed_out": False, "sandbox": "not-run"}
    else:
        runner = sandbox or DockerSandbox()
        try:
            runtime = runner.run(ingestion.root, entry, ["--json"])
            runtime_dict = runtime.as_dict()
        except SandboxError as exc:
            # Keep the no-network rule fail-closed, but still emit a partial
            # static-evidence report that explains why candidate execution did not run.
            runtime_dict = {"exit_code": 125, "stdout": "", "stderr": str(exc),
                            "duration_seconds": 0.0, "timed_out": False,
                            "sandbox": "unavailable"}
            tracer.emit("candidate_execution_unavailable", reason=str(exc))

    static = collect_static_evidence(ingestion)
    scenario_data: dict[str, Any] = {}
    if runtime_dict.get("exit_code") == 0:
        try:
            scenario_data = json.loads(runtime_dict.get("stdout", ""))
        except json.JSONDecodeError:
            scenario_data = {}
    scenario_count = int(scenario_data.get("scenario_count", 0))
    scenario_passed = int(scenario_data.get("passed", 0))
    tracer.emit("assessment_ingested", file_count=len(ingestion.files), entrypoint=ingestion.entrypoint,
                submission_sha256=ingestion.sha256)
    tracer.emit("candidate_execution_finished", exit_code=runtime_dict.get("exit_code"),
                timed_out=runtime_dict.get("timed_out"), sandbox=runtime_dict.get("sandbox"),
                scenario_count=scenario_count, scenario_passed=scenario_passed)
    runtime_trace_path = Path(ingestion.root) / "traces/candidate_runtime.jsonl"
    trace_records = scenario_data.get("trace_records", [])
    if isinstance(trace_records, list) and trace_records:
        runtime_trace_path.parent.mkdir(parents=True, exist_ok=True)
        with runtime_trace_path.open("w", encoding="utf-8") as trace_file:
            for record in trace_records:
                trace_file.write(json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n")

    checks = static["checks"]
    root = Path(ingestion.root)
    fallback_exercised = any(
        bool((row.get("response") or {}).get("model_fallback"))
        for row in scenario_data.get("results", [])
    ) or any(bool((row.get("second") or {}).get("model_fallback")) for row in scenario_data.get("results", []))
    checks.update({
        "has_budget_guard": (root / "order_support_agent/budget.py").exists(),
        "has_timeout_retry": (
            (root / "order_support_agent/models.py").exists()
            and (root / "order_support_agent/config.py").exists()
            and (root / "order_support_agent/guardrails.py").exists()
            and "exponential_backoff_retry" in (root / "order_support_agent/models.py").read_text(encoding="utf-8")
        ),
        "has_idempotency": "idempotency" in (root / "order_support_agent/tools/registry.py").read_text(encoding="utf-8"),
        "sandbox_network_none": runtime_dict.get("sandbox") == "docker-network-none",
        "has_cost_ledger": (root / "order_support_agent/models.py").exists(),
        "provider_fallback_exercised": fallback_exercised,
        "has_tool_trace": any(p.startswith("traces/") for p in ingestion.files),
        "has_assessment_report": True,
        "no_secret_pattern": not static["secret_pattern_found_in_python"],
        "runtime_exit_code_zero": runtime_dict.get("exit_code") == 0,
    })
    evidence = {
        **static,
        "checks": checks,
        "runtime_exit_code": runtime_dict.get("exit_code"),
        "scenario_count": scenario_count,
        "scenario_passed": scenario_passed,
        "scenario_pass_rate": scenario_passed / scenario_count if scenario_count else 0.0,
        "sandbox_network_none": checks["sandbox_network_none"],
        "runtime_timed_out": runtime_dict.get("timed_out", False),
        "runtime_sandbox": runtime_dict.get("sandbox"),
    }
    rubric_path = Path("rubrics/rubric.json")
    engine = RubricEngine(rubric_path)
    panel = MultiModelPanel(engine, tracer=tracer)
    grading = panel.grade(evidence, require_dual=require_dual_panel)
    tracer.emit("assessment_graded", score=grading["total_score"], total_marks=grading["total_marks"],
                panel_mode=grading["mode"], providers=grading["providers_used"],
                human_review_required=grading["human_review_required"])
    result = {"project": "Agent Development Capstone", "ingestion": ingestion.as_dict(),
              "runtime": runtime_dict, "evidence": evidence, "grading": grading}
    write_reports(result, output_dir)
    return result
