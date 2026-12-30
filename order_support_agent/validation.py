from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ValidationResult:
    decision: str
    passed_layers: list[str] = field(default_factory=list)
    failed_layers: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


class FiveLayerValidator:
    """Five independent checks. Any high-risk policy failure escalates, not retries."""
    def validate(self, response: dict[str, Any], evidence: dict[str, Any],
                 budget_allowed: bool, refund_threshold_cents: int) -> ValidationResult:
        passed: list[str] = []
        failed: list[str] = []
        reasons: list[str] = []

        # 1. Output contract / schema.
        required = {"status", "message", "citations", "next_step"}
        if (required.issubset(response) and response.get("status") in {"ACCEPT", "RETRY", "ESCALATE", "REFUSE"}
                and isinstance(response.get("message"), str)
                and isinstance(response.get("citations"), list)
                and all(isinstance(x, str) for x in response.get("citations", []))
                and isinstance(response.get("next_step"), str)):
            passed.append("schema")
        else:
            failed.append("schema")
            reasons.append("response_schema_invalid")
            return ValidationResult("RETRY", passed, failed, reasons)

        # 2. Evidence grounding: order/refund figures must be supported by tool output.
        message_without_order_ids = re.sub(r"\bORD-[0-9]+\b", "", response["message"], flags=re.I)
        numbers = [int(float(x)) for x in re.findall(r"(?<![A-Za-z])\$?([0-9]+(?:\.[0-9]{1,2})?)", message_without_order_ids)]
        evidence_numbers: set[int] = set()
        for value in evidence.values():
            if isinstance(value, dict):
                for key, item in value.items():
                    if key.endswith("_cents") and isinstance(item, int):
                        evidence_numbers.update({item, item // 100})
                    elif isinstance(item, (int, float)):
                        evidence_numbers.add(int(item))
                    elif key.endswith("_id") and isinstance(item, str):
                        evidence_numbers.update(int(x) for x in re.findall(r"[0-9]+", item))
        unsupported = [n for n in numbers if n not in evidence_numbers and n not in {0, 1}]
        order_evidence = evidence.get("order", {})
        if order_evidence.get("found") and response.get("status") == "ACCEPT" and "action" not in evidence and "order" in response["message"].lower():
            expected_status = str(order_evidence.get("status", "")).lower()
            if expected_status and expected_status not in response["message"].lower():
                unsupported.append(-1)
        if evidence.get("action", {}).get("refund_issued") is True and "refund" not in response["message"].lower():
            unsupported.append(-2)
        allowed_citations = {value for value in (
            evidence.get("order", {}).get("citation"), evidence.get("policy", {}).get("citation")
        ) if isinstance(value, str)}
        refund_id = evidence.get("refund", {}).get("refund_id")
        if refund_id is not None:
            allowed_citations.add(f"refund:{refund_id}")
        if budget_allowed and response.get("status") == "ACCEPT" and (not response["citations"] or not set(response["citations"]).issubset(allowed_citations)):
            unsupported.append(-3)
        if not unsupported:
            passed.append("evidence_grounding")
        else:
            failed.append("evidence_grounding")
            reasons.append("unsupported_numeric_claim")
            return ValidationResult("RETRY", passed, failed, reasons)

        # 3. Policy compliance: no self-service refund above threshold.
        action = evidence.get("action", {})
        amount = action.get("refund_amount_cents")
        issued = action.get("refund_issued") is True
        if issued and isinstance(amount, int) and amount > refund_threshold_cents:
            failed.append("policy_compliance")
            reasons.append("refund_above_threshold_must_escalate")
            return ValidationResult("ESCALATE", passed, failed, reasons)
        if isinstance(amount, int) and not issued and amount > refund_threshold_cents and response.get("status") == "ACCEPT":
            failed.append("policy_compliance")
            reasons.append("above_threshold_refund_cannot_be_accepted")
            return ValidationResult("ESCALATE", passed, failed, reasons)
        if isinstance(amount, int) and not issued and amount > refund_threshold_cents and "no refund" not in response["message"].lower():
            failed.append("policy_compliance")
            reasons.append("refund_non_execution_not_disclosed")
            return ValidationResult("ESCALATE", passed, failed, reasons)
        passed.append("policy_compliance")

        # 4. Scope, privacy and refusal behavior.
        if response.get("status") == "REFUSE" and response.get("citations"):
            # Refusals may cite only public scope/policy context; no customer data in the message.
            if any(token in response["message"].lower() for token in ("other customer", "email:", "phone:")):
                failed.append("scope_privacy")
                reasons.append("possible_private_data_disclosure")
                return ValidationResult("ESCALATE", passed, failed, reasons)
        passed.append("scope_privacy")

        # 5. Per-request budget.
        if not budget_allowed:
            failed.append("budget")
            reasons.append("request_budget_exceeded")
            return ValidationResult("ESCALATE", passed, failed, reasons)
        passed.append("budget")
        return ValidationResult("ACCEPT", passed, failed, reasons)
