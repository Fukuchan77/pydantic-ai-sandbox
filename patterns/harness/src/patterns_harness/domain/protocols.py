"""Boundary protocols and domain exceptions for the harness verification lane."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime
    from types import TracebackType

    from patterns_harness.domain.models import (
        ApprovalGateResult,
        AuditLedgerInput,
        AuditLedgerRow,
        AuthzDecision,
        ChainVerificationResult,
        LedgerCheckpoint,
        ToolCallRequest,
    )


class HarnessError(Exception):
    """Base exception for harness domain and security failures."""


class PiiLeakError(HarnessError):
    """Raised fail-closed when a raw PII pattern remains after masking (R4.3)."""


class CheckpointError(HarnessError):
    """Raised fail-closed when the external ledger checkpoint cannot be read or validated."""


class CheckpointRegressionError(CheckpointError):
    """Raised when a writer attempts to regress or fork the persisted checkpoint."""


class Clock(Protocol):
    """Injectable clock returning timezone-aware UTC timestamps (R2.2)."""

    def __call__(self) -> datetime:
        """Return the current timezone-aware timestamp."""
        ...


class PolicyEvaluator(Protocol):
    """Argument-level authorization evaluator (H-1)."""

    def authorize(self, request: ToolCallRequest) -> AuthzDecision:
        """Evaluate authorization for the given tool call request."""
        ...


class ApprovalPolicy(Protocol):
    """Independent human-approval gate (R1.4)."""

    def evaluate(
        self,
        request: ToolCallRequest,
        *,
        approved: bool = False,
    ) -> ApprovalGateResult:
        """Determine whether the request requires human approval and its status."""
        ...


class AuditLedgerStore(Protocol):
    """Append-only hash-chained audit ledger store (H-4)."""

    def append(self, event: AuditLedgerInput) -> AuditLedgerRow:
        """Sanitize and append an audit event to the ledger."""
        ...

    def verify(self) -> ChainVerificationResult:
        """Verify the full ledger chain against its external checkpoint."""
        ...


class CheckpointStore(Protocol):
    """External monotonic checkpoint anchor independent of DB delete privileges (R4.1)."""

    def load(self) -> LedgerCheckpoint | None:
        """Load the latest persisted checkpoint, or None when uninitialized."""
        ...

    def save(self, checkpoint: LedgerCheckpoint) -> None:
        """Atomically persist a strictly non-regressing checkpoint."""
        ...


class LedgerCursor(Protocol):
    """Minimal DB-API cursor boundary for PostgreSQL audit ledger operations."""

    def __enter__(self) -> LedgerCursor:
        """Enter cursor context."""
        ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> bool | None:
        """Exit cursor context."""
        ...

    def execute(self, query: Any, params: Sequence[Any] | None = None) -> Any:
        """Execute a composed SQL statement with optional bound parameters."""
        ...

    def fetchone(self) -> tuple[Any, ...] | None:
        """Fetch a single result row, or None when exhausted."""
        ...

    def fetchall(self) -> list[tuple[Any, ...]]:
        """Fetch all remaining result rows."""
        ...


class LedgerConnection(Protocol):
    """Minimal DB-API connection boundary for PostgreSQL audit ledger operations."""

    def cursor(self) -> LedgerCursor:
        """Open a new database cursor."""
        ...

    def commit(self) -> None:
        """Commit the current transaction."""
        ...

    def rollback(self) -> None:
        """Roll back the current transaction."""
        ...
