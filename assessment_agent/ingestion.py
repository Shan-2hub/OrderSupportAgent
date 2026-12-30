from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

IGNORED = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache", "data"}
SECRET_PATTERNS = (
    re.compile(r"sk-proj-[A-Za-z0-9_-]{20,}"),
    re.compile(r"sk-ant-api[0-9]+-[A-Za-z0-9_-]{20,}"),
    re.compile(r"sk_(?:live|test)_[A-Za-z0-9]{24,}"),
    re.compile(r"AIza[A-Za-z0-9_-]{30,}"),
    re.compile(r"AKIA[A-Z0-9]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)
TEXT_SUFFIXES = {".py", ".md", ".txt", ".json", ".jsonl", ".yml", ".yaml", ".toml", ".ini", ".ps1", ".sh", ".env"}
ENTRYPOINT_PRIORITY = ("agent.py", "main.py", "app.py", "candidate_order_support/agent.py", "cli.py")
MAX_FILES = 2000
MAX_FILE_BYTES = 2_000_000


class IngestionError(ValueError):
    pass


@dataclass
class IngestionResult:
    root: str
    entrypoint: str | None
    files: list[str]
    python_files: list[str]
    test_files: list[str]
    sha256: str
    errors: list[str]

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def ingest_submission(path: str | Path) -> IngestionResult:
    root = Path(path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise IngestionError(f"submission folder does not exist: {root}")
    files: list[str] = []
    python_files: list[str] = []
    test_files: list[str] = []
    digest = hashlib.sha256()
    errors: list[str] = []
    for item in sorted(root.rglob("*")):
        if any(part in IGNORED for part in item.relative_to(root).parts):
            continue
        # Never ingest a developer's private environment file. Keep .env.example as a template.
        if item.name == ".env" or (item.name.startswith(".env.") and item.name != ".env.example"):
            continue
        if item.is_symlink():
            errors.append(f"symlink_ignored:{item.relative_to(root)}")
            continue
        if not item.is_file():
            continue
        rel = item.relative_to(root).as_posix()
        if item.stat().st_size > MAX_FILE_BYTES:
            errors.append(f"oversized_file_ignored:{rel}")
            continue
        files.append(rel)
        if item.suffix == ".py":
            python_files.append(rel)
            if "/test" in rel or rel.startswith("tests/") or item.name.startswith("test_"):
                test_files.append(rel)
        digest.update(rel.encode())
        digest.update(item.read_bytes())
        if len(files) > MAX_FILES:
            raise IngestionError(f"submission exceeds file limit ({MAX_FILES})")
    entry = next((candidate for candidate in ENTRYPOINT_PRIORITY if candidate in files), None)
    if entry is None:
        # Fall back to the first executable-looking Python file, excluding tests.
        entry = next((p for p in python_files if p not in test_files and Path(p).name != "__init__.py"), None)
    if not files:
        raise IngestionError("submission contains no supported files")
    return IngestionResult(str(root), entry, files, python_files, test_files, digest.hexdigest(), errors)


def collect_static_evidence(result: IngestionResult) -> dict[str, Any]:
    names = set(result.files)
    joined = "\n".join(result.files)
    checks = {
        "entrypoint_detected": result.entrypoint is not None,
        "has_tests": bool(result.test_files),
        "has_readme": any(Path(p).name.lower() == "readme.md" for p in result.files),
        "has_requirements": "requirements.txt" in names,
        "has_rubric": "rubrics/rubric.json" in names,
        "has_order_agent": any(p.startswith("order_support_agent/") for p in names),
        "has_prompt_versions": all(f"order_support_agent/prompts/versions/v{i}.md" in names for i in (1, 2, 3)),
        "has_prompt_linter": "order_support_agent/prompting.py" in names,
        "has_tool_registry": "order_support_agent/tools/registry.py" in names,
        "has_five_layer_validation": "order_support_agent/validation.py" in names,
        "has_model_router": "order_support_agent/models.py" in names,
        "has_scenarios": "scenarios/order_support_scenarios.json" in names,
        "has_acceptance_table": "docs/acceptance_table.csv" in names,
        "has_trace_directory": any(p.startswith("traces/") for p in names),
        "has_multi_model_panel": "assessment_agent/panel.py" in names,
        "has_report_generator": "assessment_agent/reporting.py" in names,
        "has_sandbox_runner": "assessment_agent/sandbox.py" in names,
        "has_env_example": ".env.example" in names,
        "has_api": "order_support_agent/api.py" in names,
    }
    secret_pattern_found = False
    for relative in result.files:
        file_path = Path(result.root) / relative
        if file_path.suffix.lower() not in TEXT_SUFFIXES and file_path.name != ".env.example":
            continue
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        if any(pattern.search(content) for pattern in SECRET_PATTERNS):
            secret_pattern_found = True
            break
    return {
        "file_count": len(result.files),
        "python_file_count": len(result.python_files),
        "test_file_count": len(result.test_files),
        "entrypoint": result.entrypoint,
        "checks": checks,
        "secret_pattern_found_in_python": secret_pattern_found,
        "sha256": result.sha256,
    }
