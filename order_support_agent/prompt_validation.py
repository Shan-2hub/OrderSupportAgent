from __future__ import annotations

from .prompting import PromptRegistry


def validate_prompt_versions() -> dict:
    rows = PromptRegistry().validate_all()
    return {"versions": rows, "passed": all(row["valid"] for row in rows)}


if __name__ == "__main__":
    import json
    print(json.dumps(validate_prompt_versions(), indent=2))
