from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _runtime_summary(stdout: str) -> str:
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return stdout[-6000:]
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list):
        return stdout[-6000:]
    lines = [
        f"Scenarios: {payload.get('passed', 0)} / {payload.get('scenario_count', len(results))} passed "
        f"({payload.get('failed', 0)} failed)."
    ]
    for row in results:
        if not isinstance(row, dict):
            continue
        name = row.get("scenario", "unnamed")
        expected = row.get("expected_status", "n/a")
        actual = row.get("actual_status", "n/a")
        lines.append(f"{'PASS' if row.get('passed') else 'FAIL'} {name}: expected={expected}, actual={actual}")
    return "\n".join(lines)


def write_reports(result: dict[str, Any], output_dir: str | Path = "reports/latest") -> tuple[Path, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "assessment_report.json"
    md_path = out / "assessment_report.md"
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")

    lines = [
        "# Agent Development Assessment Report",
        "",
        f"**Score:** {result['grading']['total_score']} / {result['grading']['total_marks']}",
        f"**Panel mode:** {result['grading']['mode']}",
        f"**Providers used:** {', '.join(result['grading']['providers_used']) or 'offline deterministic evidence rules'}",
        f"**Two-vendor panel complete:** {result['grading'].get('panel_complete', len(result['grading'].get('providers_used', [])) == 2)}",
        f"**Human review required:** {result['grading']['human_review_required']}",
        f"**Provider metrics:** `{json.dumps(result['grading'].get('provider_metrics', {}), sort_keys=True)}`",
        "",
        "## Execution summary",
        "",
        f"- Entry point: `{result['ingestion'].get('entrypoint')}`",
        f"- Sandbox: `{result['runtime'].get('sandbox')}`",
        f"- Exit code: `{result['runtime'].get('exit_code')}`",
        f"- Duration: `{result['runtime'].get('duration_seconds', 0):.3f}s`",
        f"- Scenarios: {result['evidence'].get('scenario_passed', 0)} / {result['evidence'].get('scenario_count', 0)} passed",
        "",
        "## Weighted rubric",
        "",
        "| Criterion | Score | Ratio | Evidence | Remediation |",
        "|---|---:|---:|---|---|",
    ]
    for item in result["grading"]["criteria"]:
        lines.append(f"| {item['name']} | {item['score']:.2f}/{item['marks_available']} | {item['ratio']:.0%} | {'; '.join(item['evidence']) or 'No model-specific evidence'} | {item['remediation'].replace('|', '/')} |")
    lines += ["", "## Component checks", ""]
    for name, passed in result["evidence"].get("checks", {}).items():
        lines.append(f"- {'[x]' if passed else '[ ]'} {name}")
    runtime_output = _runtime_summary(result["runtime"].get("stdout", ""))
    lines += ["", "## Runtime output", "", "```text", runtime_output, "```", ""]
    if result["runtime"].get("sandbox") == "docker-network-none":
        sandbox_note = ("Candidate execution completed in Docker with `--network none`, a read-only bind mount, "
                        "memory/CPU/PID limits, dropped capabilities, and a timeout.")
    elif result["runtime"].get("sandbox") == "unavailable":
        sandbox_note = ("Candidate execution did not run because the Docker sandbox was unavailable. "
                        "The assessment is partial and based on static repository evidence; install Docker Desktop, "
                        "build the sandbox image, and rerun before treating runtime criteria as verified.")
    else:
        sandbox_note = "Candidate sandbox mode: " + str(result["runtime"].get("sandbox")) + "."
    grading = result["grading"]
    providers_used = grading.get("providers_used", [])
    provider_errors = grading.get("provider_errors", {})
    if grading.get("panel_complete", len(providers_used) == 2):
        panel_note = "Both independent model vendors completed grading."
    elif provider_errors:
        failures = ", ".join(f"{name}: {error}" for name, error in sorted(provider_errors.items()))
        panel_note = (
            f"Provider grading did not complete ({failures}); deterministic evidence scoring was used. "
            f"Human review required: {bool(grading.get('human_review_required', True))}."
        )
    elif providers_used:
        panel_note = (
            f"Only {', '.join(providers_used)} completed; this is not the required two-vendor panel. "
            f"Human review required: {bool(grading.get('human_review_required', True))}."
        )
    else:
        panel_note = (
            "No model provider completed grading; deterministic evidence scoring was used. "
            f"Human review required: {bool(grading.get('human_review_required', True))}."
        )
    lines += ["## Guardrails and limitations", "",
              sandbox_note + " " + panel_note + " Topic 17 requires two independent vendors for a complete model panel. "
              "Stripe is optional: demo mode records simulated refunds and moves no money.", ""]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
