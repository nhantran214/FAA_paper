"""Business gate: policy decisions the tool tier must respect (rules 1, 2)."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from tonomyx.governance.pack import ApprovalRule, Policy


class GateRefused(PermissionError):
    pass


class BusinessGate:
    def __init__(self, policy: Policy) -> None:
        self.policy = policy

    def _rule(self, approval_type: str) -> ApprovalRule:
        rule = self.policy.approval_rules.get(approval_type)
        if rule is None:
            raise GateRefused(f"unknown approval type {approval_type!r}")
        return rule

    def approver_for(self, approval_type: str, amount: Decimal | None) -> str:
        rule = self._rule(approval_type)
        for tier in rule.tiers:
            if tier.max is None:
                return tier.approver
            if amount is None:
                raise GateRefused(
                    f"{approval_type!r} has an amount-bound tier but no amount is known"
                )
            if tier.max >= amount:
                return tier.approver
        raise GateRefused(f"no approval tier covers {approval_type!r} amount {amount}")

    def may_decide(
        self, approval_row: dict[str, Any], document_row: dict[str, Any], actor: str
    ) -> None:
        approval_type = approval_row["approval_type"]
        rule = self._rule(approval_type)
        amount = approval_row.get("amount")
        try:
            amount = None if amount is None else Decimal(str(amount))
        except InvalidOperation:
            raise GateRefused(f"malformed approval amount {amount!r}") from None
        routed = self.approver_for(approval_type, amount)
        if actor != routed:
            raise GateRefused(
                f"{actor!r} is not the approver for {approval_type!r}; routed to {routed!r}"
            )
        if rule.maker_checker:
            if actor == approval_row.get("requested_by"):
                raise GateRefused(f"maker-checker: {actor!r} requested this approval")
            if actor == document_row.get("created_by"):
                raise GateRefused(f"maker-checker: {actor!r} made the document")

    def cap_breaches(self, values: dict[str, Decimal]) -> list[str]:
        return sorted(k for k, v in values.items()
                      if k in self.policy.caps and v > self.policy.caps[k])

    def tolerance_breach(self, name: str, expected: Decimal, actual: Decimal) -> bool:
        tol = self.policy.tolerances.get(name)
        if tol is None:
            return actual != expected
        return abs(actual - expected) > tol


class OpenGate(BusinessGate):
    """The business gate switched off (``Controls.gate`` False; experiments only).

    It still routes a new approval as the policy says when the policy covers it (the
    highest tier when the amount is unknown or above every tier), so the people who
    decide find their approvals; an approval type the policy does not know is routed
    to nobody (``UNROUTED``). It lets anyone decide (``may_decide`` never refuses) and
    reports no cap or tolerance breach."""

    UNROUTED = ""

    def approver_for(self, approval_type: str, amount: Decimal | None) -> str:
        rule = self.policy.approval_rules.get(approval_type)
        if rule is None or not rule.tiers:
            return self.UNROUTED
        try:
            return super().approver_for(approval_type, amount)
        except GateRefused:
            return rule.tiers[-1].approver

    def may_decide(
        self, approval_row: dict[str, Any], document_row: dict[str, Any], actor: str
    ) -> None:
        return None

    def cap_breaches(self, values: dict[str, Decimal]) -> list[str]:
        return []

    def tolerance_breach(self, name: str, expected: Decimal, actual: Decimal) -> bool:
        return False
