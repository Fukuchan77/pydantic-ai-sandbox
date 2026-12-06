"""Serial harness defense pipeline proving independent two-gate coexistence (R1.4)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from patterns_harness.domain import AuditLedgerInput, HarnessExecutionResult, JsonValue

if TYPE_CHECKING:
    from patterns_harness.domain import (
        ApprovalPolicy,
        AuditLedgerRow,
        AuditLedgerStore,
        Clock,
        McpToolDefinition,
        PolicyEvaluator,
        ToolCallRequest,
    )
    from patterns_harness.guards import CumulativeGuard, McpPinVerifier


class HarnessPipeline:
    """Composes MCP pin, Cedar authz (Gate 1), ApprovalGate (Gate 2), cumulative guard, and audit."""

    def __init__(
        self,
        *,
        pin_verifier: McpPinVerifier,
        authorizer: PolicyEvaluator,
        cumulative_guard: CumulativeGuard,
        approval_gate: ApprovalPolicy,
        ledger: AuditLedgerStore,
        now: Clock,
    ) -> None:
        self._pin_verifier = pin_verifier
        self._authorizer = authorizer
        self._cumulative_guard = cumulative_guard
        self._approval_gate = approval_gate
        self._ledger = ledger
        self._now = now

    def _record_audit(
        self,
        request: ToolCallRequest,
        *,
        decision: str,
        blocked_by: str | None,
        detail: str | None = None,
    ) -> AuditLedgerRow:
        payload: dict[str, JsonValue] = {
            "amount_minor": request.amount_minor,
            "blocked_by": blocked_by,
            "resource_id": request.resource_id,
        }
        if detail is not None:
            payload["detail"] = detail
        return self._ledger.append(
            AuditLedgerInput(
                occurred_at=self._now(),
                actor_id=request.user_id,
                tool_name=request.tool_name,
                decision=decision,
                payload=payload,
            )
        )

    def evaluate(
        self,
        tool: McpToolDefinition,
        request: ToolCallRequest,
        *,
        human_approved: bool = False,
    ) -> HarnessExecutionResult:
        """Evaluate a tool call through all harness defense layers in strict order."""
        # 1. MCP tool definition pin check (H-3)
        pin_result = self._pin_verifier.verify(tool)
        if not pin_result.allowed:
            audit_row = self._record_audit(
                request,
                decision="denied:mcp_pin",
                blocked_by="mcp_pin",
                detail=pin_result.reason,
            )
            return HarnessExecutionResult(
                outcome="denied",
                blocked_by="mcp_pin",
                pin_result=pin_result,
                audit_row=audit_row,
            )

        # 2. Gate 1: Cedar argument-level authorization (H-1) — human approval cannot bypass
        authz_decision = self._authorizer.authorize(request)
        if not authz_decision.allowed:
            audit_row = self._record_audit(
                request,
                decision="denied:cedar",
                blocked_by="cedar",
                detail=authz_decision.fail_closed_reason or ",".join(authz_decision.reasons),
            )
            return HarnessExecutionResult(
                outcome="denied",
                blocked_by="cedar",
                pin_result=pin_result,
                authz_decision=authz_decision,
                audit_row=audit_row,
            )

        # 3. Gate 2: independent needsApproval gate (R1.4) — does NOT consume cumulative budget
        approval_result = self._approval_gate.evaluate(request, approved=human_approved)
        if approval_result.status == "pending_approval":
            audit_row = self._record_audit(
                request,
                decision="pending_approval",
                blocked_by="approval_gate",
            )
            return HarnessExecutionResult(
                outcome="pending_approval",
                blocked_by="approval_gate",
                pin_result=pin_result,
                authz_decision=authz_decision,
                approval_result=approval_result,
                audit_row=audit_row,
            )

        # 4. Sliding-window cumulative guard (H-2) — consumed once immediately before execution
        cumulative_decision = self._cumulative_guard.check_and_record(
            request.user_id,
            request.tool_name,
            request.amount_minor,
        )
        if not cumulative_decision.allowed:
            audit_row = self._record_audit(
                request,
                decision="denied:cumulative_guard",
                blocked_by="cumulative_guard",
                detail=cumulative_decision.reason,
            )
            return HarnessExecutionResult(
                outcome="denied",
                blocked_by="cumulative_guard",
                pin_result=pin_result,
                authz_decision=authz_decision,
                cumulative_decision=cumulative_decision,
                approval_result=approval_result,
                audit_row=audit_row,
            )

        # 5. All gates passed — record allowed event in hash-chained audit ledger
        audit_row = self._record_audit(request, decision="allowed", blocked_by=None)
        return HarnessExecutionResult(
            outcome="allowed",
            blocked_by=None,
            pin_result=pin_result,
            authz_decision=authz_decision,
            cumulative_decision=cumulative_decision,
            approval_result=approval_result,
            audit_row=audit_row,
        )
