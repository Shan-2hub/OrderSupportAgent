from __future__ import annotations

import json
from pathlib import Path

import pytest

from assessment_agent.ingestion import IngestionError, ingest_submission
from assessment_agent.panel import MultiModelPanel, PanelError
from assessment_agent.reporting import write_reports
from assessment_agent.rubric import RubricEngine, RubricError
from assessment_agent.sandbox import FakeSandbox, SandboxResult
from assessment_agent.assessor import assess

ROOT = Path(__file__).resolve().parents[1]


def test_ingestion_detects_candidate_entry_and_hashes_project():
    result = ingest_submission(ROOT)
    assert result.entrypoint == "candidate_order_support/agent.py"
    assert result.sha256
    assert result.test_files


def test_ingestion_rejects_missing_folder(tmp_path):
    with pytest.raises(IngestionError):
        ingest_submission(tmp_path / "missing")


def test_rubric_weights_sum_to_100_and_rule_engine_scores(tmp_path):
    engine = RubricEngine(ROOT / "rubrics/rubric.json")
    assert engine.rubric["total_marks"] == 100
    evidence = {"checks": {"entrypoint_detected": True, "runtime_exit_code_zero": True,
                            "has_tests": True, "has_scenarios": True,
                            "scenario_pass_rate": 1.0}}
    scores = engine.heuristic_scores(evidence)
    assert len(scores) == 7
    assert sum(item["marks_available"] for item in scores) == 100


def test_panel_offline_fallback_is_explicit_and_require_dual_rejects_missing_keys(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    panel = MultiModelPanel(RubricEngine(ROOT / "rubrics/rubric.json"), 0.20)
    result = panel.grade({"checks": {}})
    assert result["providers_used"] == []
    assert result["mode"] == "offline_deterministic"
    assert result["panel_complete"] is False
    assert result["human_review_required"] is True
    with pytest.raises(PanelError):
        panel.grade({"checks": {}}, require_dual=True)


def test_panel_loads_openai_key_from_dotenv_and_flags_missing_second_vendor(
    tmp_path, monkeypatch, original_dotenv_loader
):
    from assessment_agent import panel as panel_module

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(panel_module, "_load_dotenv", original_dotenv_loader)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ASSESSOR_OPENAI_MODEL", raising=False)
    (tmp_path / ".env").write_text(
        "OPENAI_API_KEY=test-openai-key\nASSESSOR_OPENAI_MODEL=test-openai-model\n",
        encoding="utf-8",
    )
    engine = RubricEngine(ROOT / "rubrics/rubric.json")
    ids = {item["id"] for item in engine.rubric["criteria"]}
    scores = [
        {"id": item, "ratio": 0.9, "evidence": ["test evidence"], "remediation": "review"}
        for item in ids
    ]
    monkeypatch.setattr(panel_module, "_openai_grade", lambda payload: scores)

    result = MultiModelPanel(engine).grade({"checks": {}})

    assert result["providers_used"] == ["openai"]
    assert result["provider_metrics"]["openai"]["model"] == "test-openai-model"
    assert result["mode"] == "single_vendor_plus_deterministic"
    assert result["panel_complete"] is False
    assert result["human_review_required"] is True
    # Do not leak the synthetic key into other tests in this Python process.
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ASSESSOR_OPENAI_MODEL", raising=False)


def test_report_writer_emits_json_and_markdown(tmp_path):
    sample = {"ingestion": {"entrypoint": "agent.py"},
              "runtime": {"sandbox": "fixture", "exit_code": 0, "duration_seconds": 0.01, "stdout": "ok"},
              "evidence": {"scenario_passed": 1, "scenario_count": 1, "checks": {"has_tests": True}},
              "grading": {"total_score": 90, "total_marks": 100, "mode": "offline",
                          "providers_used": [], "provider_errors": {"openai": "AuthenticationError"},
                          "panel_complete": False, "human_review_required": True,
                          "criteria": []}}
    jp, mp = write_reports(sample, tmp_path)
    assert json.loads(jp.read_text())["grading"]["total_score"] == 90
    markdown = mp.read_text()
    assert "Agent Development Assessment Report" in markdown
    assert "openai: AuthenticationError" in markdown
    assert "deterministic evidence scoring was used" in markdown


def test_report_summarizes_machine_readable_candidate_output(tmp_path):
    sample = {
        "ingestion": {"entrypoint": "agent.py"},
        "runtime": {
            "sandbox": "docker-network-none",
            "exit_code": 0,
            "duration_seconds": 0.1,
            "stdout": json.dumps({
                "scenario_count": 1,
                "passed": 1,
                "failed": 0,
                "results": [{
                    "scenario": "safe_lookup",
                    "expected_status": "ACCEPT",
                    "actual_status": "ACCEPT",
                    "passed": True,
                }],
            }),
        },
        "evidence": {"scenario_passed": 1, "scenario_count": 1, "checks": {}},
        "grading": {
            "total_score": 100,
            "total_marks": 100,
            "mode": "offline_deterministic",
            "providers_used": [],
            "provider_errors": {},
            "human_review_required": True,
            "criteria": [],
        },
    }
    _, report_path = write_reports(sample, tmp_path)
    report = report_path.read_text(encoding="utf-8")
    assert "Scenarios: 1 / 1 passed (0 failed)." in report
    assert "PASS safe_lookup: expected=ACCEPT, actual=ACCEPT" in report


def test_assessor_runs_with_injected_sandbox_and_emits_reports(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    fake_output = json.dumps({"scenario_count": 9, "passed": 9, "failed": 0, "results": [
        {"scenario": "mock", "passed": True, "response": {"model_fallback": True}}
    ]})
    fake = FakeSandbox(SandboxResult(0, fake_output, "", 0.2, False, "docker-network-none"))
    out = tmp_path / "report"
    result = assess(ROOT, out, sandbox=fake)
    assert result["runtime"]["exit_code"] == 0
    assert result["evidence"]["scenario_pass_rate"] == 1.0
    assert (out / "assessment_report.json").exists()
    assert (out / "assessment_report.md").exists()


def test_panel_reconciles_two_vendor_disagreement(monkeypatch, tmp_path):
    from assessment_agent import panel as panel_module
    from order_support_agent.observability import JsonlTracer
    monkeypatch.setattr(panel_module.os, "environ", {
        "OPENAI_API_KEY": "offline-test-key-openai",
        "ANTHROPIC_API_KEY": "offline-test-key-anthropic",
    })
    engine = RubricEngine(ROOT / "rubrics/rubric.json")
    panel_trace = tmp_path / "panel.jsonl"
    instance = MultiModelPanel(engine, disagreement_threshold=0.20, tracer=JsonlTracer(panel_trace))
    ids = {item["id"] for item in engine.rubric["criteria"]}
    high = [{"id": item, "ratio": 1.0, "evidence": ["model evidence"], "remediation": "none"} for item in ids]
    low = [{"id": item, "ratio": 0.0, "evidence": ["no evidence"], "remediation": "add evidence"} for item in ids]
    monkeypatch.setattr(panel_module, "_openai_grade", lambda payload: high)
    monkeypatch.setattr(panel_module, "_anthropic_grade", lambda payload: low)
    result = instance.grade({"checks": {}})
    assert result["providers_used"] == ["anthropic", "openai"]
    assert result["human_review_required"] is True
    assert all(row["reconciled"] is True for row in result["criteria"])
    assert set(result["provider_metrics"]) == {"openai", "anthropic"}
    trace_events = [json.loads(line)["event"] for line in panel_trace.read_text().splitlines()]
    assert trace_events.count("panel_provider_started") == 2
    assert trace_events.count("panel_provider_succeeded") == 2
    assert "panel_grading_completed" in trace_events


def test_openai_panel_uses_completion_token_limit_parameter(monkeypatch):
    from types import SimpleNamespace
    import openai
    from assessment_agent.panel import _openai_grade

    captured = {}
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
            "scores": [{
                "id": "criterion",
                "ratio": 0.8,
                "evidence": ["observed"],
                "remediation": "none",
            }]
        })))],
    )

    def create(**kwargs):
        captured.update(kwargs)
        return response

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-key")
    monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: fake_client)
    result = _openai_grade({"criterion_ids": ["criterion"]})

    assert result[0]["ratio"] == 0.8
    assert captured["max_completion_tokens"] == 3000
    assert "max_tokens" not in captured
    assert "temperature" not in captured


def test_docker_sandbox_uses_network_none_and_stages_without_env(tmp_path, monkeypatch):
    import subprocess
    from assessment_agent import sandbox as sandbox_module
    from assessment_agent.sandbox import DockerSandbox

    (tmp_path / "candidate.py").write_text("print('ok')", encoding="utf-8")
    (tmp_path / ".env").write_text("OPENAI_API_KEY=must-not-be-staged", encoding="utf-8")
    (tmp_path / ".env.example").write_text("OPENAI_API_KEY=", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "secret.txt").write_text("no", encoding="utf-8")
    monkeypatch.setattr(sandbox_module.shutil, "which", lambda _: "docker")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if "image" in command:
            return subprocess.CompletedProcess(command, 0, "ok", "")
        mount_arg = command[command.index("--mount") + 1]
        staged = Path(mount_arg.split("src=", 1)[1].split(",dst=", 1)[0])
        assert not (staged / ".env").exists()
        assert not (staged / ".env.example").exists()
        assert not (staged / ".git").exists()
        assert "--network" in command and command[command.index("--network") + 1] == "none"
        return subprocess.CompletedProcess(command, 0, '{"ok":true}', "")

    monkeypatch.setattr(sandbox_module.subprocess, "run", fake_run)
    result = DockerSandbox(timeout=3).run(tmp_path, "candidate.py", ["--json"])
    assert result.exit_code == 0
    assert result.sandbox == "docker-network-none"


def test_ingestion_excludes_private_env_and_detects_secret_in_non_python_text(tmp_path):
    from assessment_agent.ingestion import collect_static_evidence

    (tmp_path / "agent.py").write_text("print('ok')", encoding="utf-8")
    (tmp_path / ".env").write_text("OPENAI_API_KEY=placeholder", encoding="utf-8")
    synthetic_key = "sk-proj-" + ("1234567890" * 3)
    (tmp_path / "README.md").write_text("Example leaked key: " + synthetic_key, encoding="utf-8")
    result = ingest_submission(tmp_path)
    assert ".env" not in result.files
    evidence = collect_static_evidence(result)
    assert evidence["secret_pattern_found_in_python"] is True


def test_sandbox_refuses_to_stage_credential_like_source(tmp_path, monkeypatch):
    import subprocess
    from assessment_agent import sandbox as sandbox_module
    from assessment_agent.sandbox import DockerSandbox, SandboxError

    (tmp_path / "candidate.py").write_text("print('ok')", encoding="utf-8")
    synthetic_key = "sk-proj-" + ("1234567890" * 3)
    (tmp_path / "README.md").write_text(synthetic_key, encoding="utf-8")
    monkeypatch.setattr(sandbox_module.shutil, "which", lambda _: "docker")
    monkeypatch.setattr(sandbox_module.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, "ok", ""))
    with pytest.raises(SandboxError, match="credential-like material"):
        DockerSandbox().run(tmp_path, "candidate.py")


def test_require_dual_panel_fails_when_a_vendor_call_fails(monkeypatch):
    from assessment_agent import panel as panel_module

    monkeypatch.setattr(panel_module.os, "environ", {
        "OPENAI_API_KEY": "offline-test-key-openai",
        "ANTHROPIC_API_KEY": "offline-test-key-anthropic",
    })
    engine = RubricEngine(ROOT / "rubrics/rubric.json")
    ids = {item["id"] for item in engine.rubric["criteria"]}
    valid = [{"id": item, "ratio": 0.8, "evidence": ["evidence"], "remediation": "review"} for item in ids]
    monkeypatch.setattr(panel_module, "_openai_grade", lambda payload: valid)
    monkeypatch.setattr(panel_module, "_anthropic_grade", lambda payload: (_ for _ in ()).throw(RuntimeError("offline")))
    with pytest.raises(PanelError, match="did not complete successfully"):
        MultiModelPanel(engine).grade({"checks": {}}, require_dual=True)


def test_assessor_emits_partial_report_when_docker_unavailable(tmp_path, monkeypatch):
    from assessment_agent import assessor as assessor_module
    from assessment_agent.sandbox import SandboxError

    monkeypatch.chdir(ROOT)

    class MissingDockerSandbox:
        def run(self, *args, **kwargs):
            raise SandboxError("Docker is not installed in this test environment.")

    monkeypatch.setattr(assessor_module, "DockerSandbox", MissingDockerSandbox)
    out = tmp_path / "partial-report"
    result = assess(ROOT, out)

    assert result["runtime"]["sandbox"] == "unavailable"
    assert result["runtime"]["exit_code"] == 125
    assert result["evidence"]["sandbox_network_none"] is False
    report = (out / "assessment_report.md").read_text(encoding="utf-8")
    assert "assessment is partial" in report
    assert "static repository evidence" in report
