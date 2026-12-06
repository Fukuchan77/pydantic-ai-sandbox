"""Independent human-approval gate mirroring ``needsApproval`` semantics (R1.4)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from patterns_harness.domain import ApprovalGateResult

if TYPE_CHECKING:
    from patterns_harness.domain import ToolCallRequest


class ApprovalGate:
    """Evaluates whether a tool call requires human approval independently of Cedar."""

    def __init__(
        self,
        always_require: frozenset[str],
        amount_threshold_minor: int | None = None,
    ) -> None:
        self._always_require = always_require
        self._amount_threshold_minor = amount_threshold_minor

    def evaluate(
        self,
        request: ToolCallRequest,
        *,
        approved: bool = False,
    ) -> ApprovalGateResult:
        """Determine approval requirement and status for a tool call."""
        requires_by_tool = request.tool_name in self._always_require
        requires_by_amount = (
            self._amount_threshold_minor is not None
            and request.amount_minor >= self._amount_threshold_minor
        )
        if not (requires_by_tool or requires_by_amount):
            return ApprovalGateResult(needs_approval=False, status="not_required")

        status = "approved" if approved else "pending_approval"
        return ApprovalGateResult(needs_approval=True, status=status)
