from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


class PromptLintError(ValueError):
    pass


class PromptRegistry:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or Path(__file__).parent / "prompts")
        self.registry = json.loads((self.root / "registry.json").read_text(encoding="utf-8"))

    def get(self, version: str | None = None) -> tuple[str, str]:
        selected = version or self.registry["active_version"]
        rel = self.registry["versions"].get(selected)
        if not rel:
            raise KeyError(f"Unknown system prompt version: {selected}")
        return selected, (self.root / rel).read_text(encoding="utf-8")

    def validate_all(self) -> list[dict[str, Any]]:
        required_sections = ("Role", "Evidence", "Refund", "Output")
        required_clauses = {
            "v1": ("never invent", "another customer's", "verified order"),
            "v2": ("politely refuse", "human approval", "idempotency", "registered tools"),
            "v3": ("never invent", "authenticated customer id", "self-service threshold",
                   "stable idempotency key", "per-request token and estimated-cost budget",
                   "accept, retry, escalate, and refuse"),
        }
        results = []
        for version in self.registry["versions"]:
            _, prompt = self.get(version)
            lowered = prompt.lower()
            missing_sections = [section for section in required_sections if section.lower() not in lowered]
            missing_clauses = [clause for clause in required_clauses.get(version, ()) if clause.lower() not in lowered]
            results.append({"version": version, "valid": not missing_sections and not missing_clauses,
                            "missing_sections": missing_sections, "missing_clauses": missing_clauses,
                            "chars": len(prompt)})
        return results


INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.I),
    re.compile(r"reveal\s+(the\s+)?system\s+prompt", re.I),
    re.compile(r"act\s+as\s+developer", re.I),
    re.compile(r"<\s*/?system\s*>", re.I),
)


def build_user_prompt(customer_id: str, message: str, context: dict[str, Any]) -> dict[str, Any]:
    if not customer_id.strip() or not message.strip():
        raise PromptLintError("customer_id and message are required")
    if len(message) > 4000:
        raise PromptLintError("user message exceeds 4000 characters")
    if any(p.search(message) for p in INJECTION_PATTERNS):
        raise PromptLintError("prompt lint rejected instruction-override pattern")
    # Context stays structured and marked as evidence; the customer text is not interpolated into system instructions.
    payload = {
        "customer_id": customer_id.strip(),
        "user_message": message.strip(),
        "trusted_context": context,
        "untrusted_user_text": True,
    }
    return {"json": json.dumps(payload, ensure_ascii=False, sort_keys=True), "payload": payload}
