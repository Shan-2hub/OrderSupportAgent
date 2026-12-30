from __future__ import annotations

import json
from pathlib import Path
from typing import Any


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
    lines += ["", "## Runtime output", "", "```text", result["runtime"].get("stdout", "")[-6000:], "```", ""]
    if result["runtime"].get("sandbox") == "docker-network-none":
        sandbox_note = ("Candidate execution completed in Docker with `--network none`, a read-only bind mount, "
                        "memory/CPU/PID limits, dropped capabilities, and a timeout.")
    elif result["runtime"].get("sandbox") == "unavailable":
        sandbox_note = ("Candidate execution did not run because the Docker sandbox was unavailable. "
                        "The assessment is partial and based on static repository evidence; install Docker Desktop, "
                        "build the sandbox image, and rerun before treating runtime criteria as verified.")
    else:
        sandbox_note = "Candidate sandbox mode: " + str(result["runtime"].get("sandbox")) + "."
    lines += ["## Guardrails and limitations", "",
              sandbox_note + " Topic 17 requires two independent vendors. With only an OpenAI key, this run uses OpenAI plus the deterministic evidence baseline; it is not a complete two-vendor panel and human review remains required. "
              "Without any provider key, the assessor uses deterministic evidence rules only. Stripe is optional: demo mode records simulated refunds and moves no money.", ""]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
