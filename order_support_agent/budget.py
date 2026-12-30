from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    estimated_tokens: int
    estimated_cost_usd: float
    reason: str | None = None
    estimated_total_tokens: int = 0


class BudgetGuard:
    """Conservative preflight token and cost guard; rates are configurable estimates."""

    def __init__(self, max_tokens: int = 5000, max_cost_usd: float = 0.02,
                 input_usd_per_million: float = 0.10, output_usd_per_million: float = 0.50) -> None:
        self.max_tokens = max_tokens
        self.max_cost_usd = max_cost_usd
        self.input_rate = input_usd_per_million
        self.output_rate = output_usd_per_million

    @staticmethod
    def count_tokens(text: str) -> int:
        # Deterministic, dependency-free conservative estimate; replace with provider tokenizers if needed.
        return max(1, math.ceil(len(text.encode("utf-8")) / 3.5)) if text else 0

    def check(self, payload: str, expected_output_tokens: int = 500) -> BudgetDecision:
        input_tokens = self.count_tokens(payload)
        total_tokens = input_tokens + expected_output_tokens
        cost = (input_tokens * self.input_rate + expected_output_tokens * self.output_rate) / 1_000_000
        if total_tokens > self.max_tokens:
            return BudgetDecision(False, input_tokens, cost, "request_token_budget_exceeded", total_tokens)
        if cost > self.max_cost_usd:
            return BudgetDecision(False, input_tokens, cost, "request_cost_budget_exceeded", total_tokens)
        return BudgetDecision(True, input_tokens, cost, None, total_tokens)
