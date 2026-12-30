from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class RubricError(ValueError):
    pass


class RubricEngine:
    def __init__(self, rubric_path: str | Path = "rubrics/rubric.json") -> None:
        self.rubric_path = Path(rubric_path)
        self.rubric = json.loads(self.rubric_path.read_text(encoding="utf-8"))
        criteria = self.rubric.get("criteria", [])
        total = sum(int(item["marks"]) for item in criteria)
        if not criteria or total != int(self.rubric.get("total_marks", 0)):
            raise RubricError("rubric weights must sum to total_marks")

    def heuristic_scores(self, evidence: dict[str, Any]) -> list[dict[str, Any]]:
        checks = evidence.get("checks", {})
        results = []
        for criterion in self.rubric["criteria"]:
            check_names = criterion.get("evidence_checks", [])
            values = [bool(evidence.get(name, checks.get(name, False))) for name in check_names]
            ratio = sum(values) / len(values) if values else 0.0
            missing = [name for name, value in zip(check_names, values) if not value]
            results.append({
                "id": criterion["id"], "name": criterion["name"], "marks_available": criterion["marks"],
                "ratio": round(ratio, 3), "score": round(criterion["marks"] * ratio, 2),
                "evidence": [name for name, value in zip(check_names, values) if value],
                "remediation": self._remediation(criterion["id"], missing),
                "source": "deterministic_evidence_rules",
            })
        return results

    @staticmethod
    def _remediation(criterion_id: str, missing: list[str]) -> str:
        if not missing:
            return "No immediate remediation indicated by the collected evidence; keep the trace and test artefacts current."
        actions = {
            "working_code": "Provide a detectable entrypoint and ensure it exits successfully in the no-network sandbox.",
            "core_technique": "Complete the missing prompt, tool permission/idempotency, validation, or router component and add a scenario exercising it.",
            "testing_evidence": "Add deterministic tests and scenario coverage for normal, refusal, retry, escalation, idempotency and budget paths.",
            "robustness": "Add bounded timeouts/retries, token/cost checks, permission enforcement, idempotency and Docker network isolation.",
            "measurement": "Record provider routing, latency/token usage and cost-ledger entries; exercise a fallback path.",
            "traceability": "Emit structured trace events for model, tool, validator, escalation and report actions.",
            "code_quality": "Pin dependencies, document setup and keep credentials only in local environment variables.",
        }
        return actions.get(criterion_id, "Address missing evidence: " + ", ".join(missing))
