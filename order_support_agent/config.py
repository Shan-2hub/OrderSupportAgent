from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Tiny .env loader; process environment always wins."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        current = os.environ.get(key.strip())
        if current is None or not current.strip():
            os.environ[key.strip()] = value.strip().strip('"').strip("'")


@dataclass(frozen=True)
class Settings:
    max_request_tokens: int = 5000
    max_request_cost_usd: float = 0.02
    refund_escalation_threshold_usd: float = 50.0
    max_tool_calls: int = 5
    max_retries: int = 1
    request_timeout_seconds: int = 15
    router_mode: str = "auto"
    openai_model: str = "gpt-4o-mini"
    anthropic_model: str = "claude-haiku-5-5"
    ollama_model: str = "qwen2.5:7b-instruct"
    ollama_base_url: str = "http://localhost:11434/v1"
    disagreement_threshold: float = 0.20

    @classmethod
    def from_env(cls) -> "Settings":
        _load_dotenv()
        return cls(
            max_request_tokens=int(os.getenv("MAX_REQUEST_TOKENS", "5000")),
            max_request_cost_usd=float(os.getenv("MAX_REQUEST_COST_USD", "0.02")),
            refund_escalation_threshold_usd=float(os.getenv("REFUND_ESCALATION_THRESHOLD_USD", "50")),
            max_tool_calls=int(os.getenv("MAX_TOOL_CALLS", "5")),
            max_retries=int(os.getenv("MAX_RETRIES", "1")),
            request_timeout_seconds=int(os.getenv("REQUEST_TIMEOUT_SECONDS", "15")),
            router_mode=os.getenv("MODEL_ROUTER_MODE", "auto"),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            anthropic_model=os.getenv("ANTHROPIC_SIMPLE_MODEL", "claude-haiku-5-5"),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct"),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
            disagreement_threshold=float(os.getenv("PANEL_DISAGREEMENT_THRESHOLD", "0.20")),
        )
