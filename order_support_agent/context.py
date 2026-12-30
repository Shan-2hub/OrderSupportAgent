from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .budget import BudgetGuard


@dataclass(frozen=True)
class ContextRegion:
    name: str
    priority: int
    content: dict[str, Any]


class ContextPacker:
    """Packs bounded trusted context regions in priority order; user text remains separate."""
    def __init__(self, max_tokens: int = 2500) -> None:
        self.max_tokens = max_tokens

    def pack(self, regions: list[ContextRegion]) -> dict[str, Any]:
        packed: dict[str, Any] = {}
        selected: list[str] = []
        used = 0
        for region in sorted(regions, key=lambda x: x.priority, reverse=True):
            serialized = str(region.content)
            cost = BudgetGuard.count_tokens(serialized)
            if used + cost > self.max_tokens:
                continue
            packed[region.name] = region.content
            selected.append(region.name)
            used += cost
        return {"regions": packed, "selected_regions": selected, "estimated_tokens": used,
                "max_tokens": self.max_tokens}
