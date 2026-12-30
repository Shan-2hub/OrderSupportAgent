from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class SandboxError(RuntimeError):
    pass


SECRET_PATTERNS = (
    re.compile(r"sk-proj-[A-Za-z0-9_-]{20,}"),
    re.compile(r"sk-ant-api[0-9]+-[A-Za-z0-9_-]{20,}"),
    re.compile(r"sk_(?:live|test)_[A-Za-z0-9]{24,}"),
    re.compile(r"AIza[A-Za-z0-9_-]{30,}"),
    re.compile(r"AKIA[A-Z0-9]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


@dataclass
class SandboxResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float
    timed_out: bool
    sandbox: str

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


class DockerSandbox:
    """Runs candidate code in a no-network, resource-limited, read-only Docker container."""
    def __init__(self, image: str = "agent-capstone-sandbox:latest", timeout: int = 45) -> None:
        self.image = image
        self.timeout = timeout

    def run(self, submission_root: str | Path, entrypoint: str,
            args: list[str] | None = None) -> SandboxResult:
        docker = shutil.which("docker")
        if not docker:
            raise SandboxError("Docker is required for the no-network candidate sandbox. Install Docker Desktop first.")
        root = Path(submission_root).resolve()
        relative_entry = Path(entrypoint)
        if relative_entry.is_absolute() or ".." in relative_entry.parts:
            raise SandboxError("entrypoint must be a safe path relative to the submission root")
        if not (root / relative_entry).is_file():
            raise SandboxError(f"candidate entrypoint not found: {entrypoint}")
        image_check = subprocess.run([docker, "image", "inspect", self.image],
                                     capture_output=True, text=True, timeout=10)
        if image_check.returncode != 0:
            raise SandboxError(
                f"sandbox image {self.image!r} is not built. Run: docker build -t {self.image} -f Dockerfile.sandbox ."
            )

        # Stage an allowlisted file copy. Never mount the user's .env, credentials,
        # virtualenv, database, Git history, runtime traces, or symlinks into the sandbox.
        ignored_dirs = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache", "data", "traces", "reports"}
        with tempfile.TemporaryDirectory(prefix="candidate-sandbox-") as temp_dir:
            os.chmod(temp_dir, 0o755)
            staged = Path(temp_dir) / "submission"
            staged.mkdir(parents=True, exist_ok=True)
            os.chmod(staged, 0o755)
            for item in root.rglob("*"):
                rel = item.relative_to(root)
                if any(part in ignored_dirs for part in rel.parts):
                    continue
                if item.is_symlink() or not item.is_file():
                    continue
                if item.name == ".env" or item.name.startswith(".env."):
                    continue
                if item.stat().st_size > 2_000_000:
                    continue
                if item.suffix.lower() in {".py", ".md", ".txt", ".json", ".jsonl", ".yml", ".yaml", ".toml", ".ini", ".ps1", ".sh"}:
                    content = item.read_bytes()
                    if any(pattern.search(content.decode("utf-8", errors="ignore")) for pattern in SECRET_PATTERNS):
                        raise SandboxError(f"credential-like material detected in {rel}; refusing to stage candidate source")
                destination = staged / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(item, destination)
            if not (staged / relative_entry).is_file():
                raise SandboxError("entrypoint was excluded from the safe sandbox staging copy")
            command = [docker, "run", "--rm", "--pull=never", "--network", "none",
                       "--memory", "256m", "--cpus", "1.0", "--pids-limit", "64",
                       "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                       "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
                       "--mount", f"type=bind,src={staged},dst=/workspace,readonly",
                       "--workdir", "/workspace", self.image, "python", relative_entry.as_posix(), *(args or ["--json"])]
            started = time.perf_counter()
            try:
                result = subprocess.run(command, capture_output=True, text=True,
                                        timeout=self.timeout, check=False)
                return SandboxResult(result.returncode, result.stdout[-200000:], result.stderr[-6000:],
                                     time.perf_counter() - started, False, "docker-network-none")
            except subprocess.TimeoutExpired as exc:
                stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
                return SandboxResult(124, stdout[-200000:], stderr[-6000:],
                                     time.perf_counter() - started, True, "docker-network-none")



class FakeSandbox:
    """Deterministic test runner; never used for production candidate assessment."""
    def __init__(self, result: SandboxResult | None = None) -> None:
        self.result = result or SandboxResult(0, json.dumps({"scenario_count": 1, "passed": 1, "failed": 0, "results": []}), "", 0.01, False, "fake-test-runner")

    def run(self, submission_root: str | Path, entrypoint: str, args: list[str] | None = None) -> SandboxResult:
        return self.result
