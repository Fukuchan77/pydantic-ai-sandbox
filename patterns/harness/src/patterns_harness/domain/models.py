"""Strict Pydantic domain models and constants for the harness verification lane."""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    Strict,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    model_validator,
)

GENESIS_HASH: str = "0" * 64
RESERVED_CEDAR_CONTEXT_KEYS: frozenset[str] = frozenset({"amount_minor", "user_role"})
_HEX_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _validate_hex_sha256(value: str) -> str:
    if not _HEX_SHA256_RE.fullmatch(value):
        msg = "expected a 64-character lowercase hexadecimal SHA-256 digest"
        raise ValueError(msg)
    return value


def _validate_aware_datetime(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        msg = "datetime must be timezone-aware"
        raise ValueError(msg)
    return value


def _validate_finite_float(value: float) -> float:
    if not math.isfinite(value):
        msg = "float value must be finite (NaN and Infinity are forbidden)"
        raise ValueError(msg)
    return value


HexSha256 = Annotated[str, AfterValidator(_validate_hex_sha256)]
AwareDatetime = Annotated[datetime, AfterValidator(_validate_aware_datetime)]
FiniteFloat = Annotated[StrictFloat, AfterValidator(_validate_finite_float)]

type JsonScalar = StrictBool | StrictInt | FiniteFloat | StrictStr | None
type JsonValue = (
    JsonScalar
    | Annotated[list[JsonValue], Strict()]
    | Annotated[dict[StrictStr, JsonValue], Strict()]
)


class _StrictModel(BaseModel):
    """Base model enforcing immutability and rejecting unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class ToolCallRequest(_StrictModel):
    """Typed tool-invocation request evaluated across all harness gates."""

    user_id: str = Field(min_length=1)
    user_role: str
    tool_name: str = Field(min_length=1)
    resource_id: str
    amount_minor: StrictInt = Field(ge=0)
    arguments: dict[str, StrictStr | StrictInt | StrictBool] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _forbid_reserved_context_keys(self) -> ToolCallRequest:
        colliding = sorted(RESERVED_CEDAR_CONTEXT_KEYS & self.arguments.keys())
        if colliding:
            msg = f"arguments cannot contain reserved Cedar context key(s): {', '.join(colliding)}"
            raise ValueError(msg)
        return self


class AuthzDecision(_StrictModel):
    """Normalized Cedar authorization decision (H-1)."""

    allowed: bool
    decision: Literal["allow", "deny"]
    reasons: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    fail_closed_reason: str | None = None


class ApprovalGateResult(_StrictModel):
    """Independent human-approval gate decision (R1.4)."""

    needs_approval: bool
    status: Literal["approved", "pending_approval", "not_required"]


class CumulativePolicy(_StrictModel):
    """Sliding-window cumulative sum/count limits for a tool (H-2)."""

    window_seconds: float = Field(gt=0, allow_inf_nan=False)
    max_sum_minor: StrictInt | None = Field(default=None, ge=0)
    max_count: StrictInt | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _require_at_least_one_limit(self) -> CumulativePolicy:
        if self.max_sum_minor is None and self.max_count is None:
            msg = "CumulativePolicy requires max_sum_minor or max_count (or both)"
            raise ValueError(msg)
        return self


class CumulativeDecision(_StrictModel):
    """Result of an atomic cumulative window check and optional record (H-2)."""

    allowed: bool
    window_sum_minor: int
    window_count: int
    reason: str | None = None


class McpToolDefinition(_StrictModel):
    """MCP tool metadata whose canonical SHA-256 is verified against pins (H-3)."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    name: str = Field(min_length=1)
    description: str
    input_schema: dict[str, JsonValue] = Field(alias="inputSchema")


class PinVerificationResult(_StrictModel):
    """Result of verifying an MCP tool definition against committed pins (H-3)."""

    allowed: bool
    tool_name: str
    actual_hash: HexSha256
    expected_hash: str | None = None
    reason: Literal["matched", "unpinned", "hash_mismatch", "invalid_pin", "tool_name_mismatch"]


class AuditLedgerInput(_StrictModel):
    """Raw audit event prior to mandatory PII masking and persistence (H-4)."""

    occurred_at: AwareDatetime
    actor_id: str
    tool_name: str
    decision: str
    payload: dict[str, JsonValue] = Field(default_factory=dict)


class SanitizedAuditInput(_StrictModel):
    """Audit event verified to be free of raw PII patterns across all columns (H-4)."""

    occurred_at: AwareDatetime
    actor_id: str
    tool_name: str
    decision: str
    payload_json: str


class AuditLedgerRow(_StrictModel):
    """Persisted hash-chained audit ledger row (H-4)."""

    seq: int = Field(ge=1)
    occurred_at: AwareDatetime
    actor_id: str
    tool_name: str
    decision: str
    payload_json: str
    prev_hash: HexSha256
    row_hash: HexSha256


class LedgerCheckpoint(_StrictModel):
    """External tamper-evident anchor for detecting tail truncation (H-4)."""

    last_seq: int = Field(ge=0)
    head_hash: HexSha256


class ChainVerificationResult(_StrictModel):
    """Outcome of verifying an audit ledger hash chain against a checkpoint (H-4)."""

    valid: bool
    checked_rows: int = Field(ge=0)
    failure_seq: int | None = None
    failure_reason: str | None = None


class HarnessExecutionResult(_StrictModel):
    """Combined outcome of evaluating a tool call through HarnessPipeline."""

    outcome: Literal["allowed", "denied", "pending_approval"]
    blocked_by: Literal["mcp_pin", "cedar", "cumulative_guard", "approval_gate"] | None = None
    pin_result: PinVerificationResult
    authz_decision: AuthzDecision | None = None
    cumulative_decision: CumulativeDecision | None = None
    approval_result: ApprovalGateResult | None = None
    audit_row: AuditLedgerRow | None = None
