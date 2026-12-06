"""Deterministic test fakes for the harness unit suite."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from psycopg import sql

from patterns_harness.domain import CheckpointError, CheckpointRegressionError

if TYPE_CHECKING:
    from collections.abc import Sequence
    from types import TracebackType

    from patterns_harness.domain import LedgerCheckpoint


class FakeClock:
    """Deterministic injectable clock for unit tests (R2.2)."""

    def __init__(self, initial: datetime | None = None) -> None:
        self._now = initial if initial is not None else datetime(2026, 12, 6, 0, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        """Return the current fake timestamp."""
        return self._now

    def advance(self, delta: float | timedelta) -> datetime:
        """Advance the clock by ``delta`` seconds or a ``timedelta`` and return the new time."""
        step = delta if isinstance(delta, timedelta) else timedelta(seconds=delta)
        self._now = self._now + step
        return self._now


class InMemoryCheckpointStore:
    """In-memory ``CheckpointStore`` fake supporting injected load/save failures."""

    def __init__(
        self,
        *,
        fail_on_load: bool = False,
        fail_on_save: bool = False,
    ) -> None:
        self.checkpoint: LedgerCheckpoint | None = None
        self.fail_on_load = fail_on_load
        self.fail_on_save = fail_on_save

    def load(self) -> LedgerCheckpoint | None:
        """Return stored checkpoint or raise ``CheckpointError`` when configured."""
        if self.fail_on_load:
            msg = "simulated checkpoint store read failure"
            raise CheckpointError(msg)
        return self.checkpoint

    def save(self, checkpoint: LedgerCheckpoint) -> None:
        """Store checkpoint monotonically or raise when configured to fail."""
        if self.fail_on_save:
            msg = "simulated checkpoint store write failure"
            raise CheckpointError(msg)
        if self.checkpoint is not None and (
            self.checkpoint.last_seq > checkpoint.last_seq
            or (
                self.checkpoint.last_seq == checkpoint.last_seq
                and self.checkpoint.head_hash != checkpoint.head_hash
            )
        ):
            msg = "simulated checkpoint regression"
            raise CheckpointRegressionError(msg)
        self.checkpoint = checkpoint


class _FakeLedgerCursor:
    def __init__(self, conn: FakeLedgerConnection) -> None:
        self._conn = conn
        self._result_one: tuple[Any, ...] | None = None
        self._result_all: list[tuple[Any, ...]] = []

    def __enter__(self) -> _FakeLedgerCursor:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        return None

    def execute(self, query: Any, params: Sequence[Any] | None = None) -> None:
        self._conn.executed_queries.append((query, tuple(params) if params is not None else None))
        rendered = query.as_string(None) if isinstance(query, sql.Composed) else str(query)
        self._conn.rendered_sql.append(rendered)
        upper = rendered.upper()

        if self._conn.fail_on_insert and upper.startswith("INSERT INTO"):
            msg = "simulated database insert failure"
            raise RuntimeError(msg)

        if upper.startswith("LOCK TABLE") and "EXCLUSIVE" in upper:
            msg = (
                "app_role with INSERT/SELECT only cannot acquire EXCLUSIVE table lock in PostgreSQL"
            )
            raise PermissionError(msg)

        if upper.startswith("SELECT PG_ADVISORY_XACT_LOCK"):
            self._conn.lock_statements.append(rendered)
            self._result_one = (None,)
            self._result_all = []
        elif upper.startswith("SELECT ROW_HASH FROM"):
            self._result_one = (self._conn.rows[-1][7],) if self._conn.rows else None
        elif upper.startswith("SELECT NEXTVAL"):
            self._conn.next_seq += 1
            self._result_one = (self._conn.next_seq,)
        elif upper.startswith("INSERT INTO"):
            assert params is not None
            self._conn.pending_rows.append(tuple(params))
        elif upper.startswith("SELECT SEQ, OCCURRED_AT"):
            self._result_all = sorted(self._conn.rows, key=lambda r: r[0])

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._result_one

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._result_all)


class FakeLedgerConnection:
    """In-memory DB-API fake recording composed SQL statements and simulating transactions."""

    def __init__(self, *, fail_on_insert: bool = False) -> None:
        self.executed_queries: list[tuple[Any, tuple[Any, ...] | None]] = []
        self.rendered_sql: list[str] = []
        self.lock_statements: list[str] = []
        self.rows: list[tuple[Any, ...]] = []
        self.pending_rows: list[tuple[Any, ...]] = []
        self.next_seq: int = 0
        self.commits: int = 0
        self.rollbacks: int = 0
        self.fail_on_insert = fail_on_insert

    def cursor(self) -> _FakeLedgerCursor:
        """Open a fake cursor bound to this connection."""
        return _FakeLedgerCursor(self)

    def commit(self) -> None:
        """Promote pending rows into committed storage."""
        self.rows.extend(self.pending_rows)
        self.pending_rows.clear()
        self.commits += 1

    def rollback(self) -> None:
        """Discard pending uncommitted rows."""
        self.pending_rows.clear()
        self.rollbacks += 1


class InMemoryAuditLedgerStore:
    """In-memory ``AuditLedgerStore`` backed by real ``PiiMasker`` and ``verify_chain``."""

    def __init__(self) -> None:
        from patterns_harness.guards.pii import PiiMasker

        self._masker = PiiMasker()
        self.rows: list[Any] = []

    def append(self, event: Any) -> Any:
        """Mask PII and append a hash-chained ``AuditLedgerRow`` in memory."""
        from patterns_harness.domain import GENESIS_HASH, AuditLedgerRow
        from patterns_harness.guards.ledger import compute_row_hash

        sanitized = self._masker.sanitize_audit_input(event)
        seq = len(self.rows) + 1
        prev_hash = self.rows[-1].row_hash if self.rows else GENESIS_HASH
        row_hash = compute_row_hash(
            seq=seq,
            occurred_at=sanitized.occurred_at,
            actor_id=sanitized.actor_id,
            tool_name=sanitized.tool_name,
            decision=sanitized.decision,
            payload_json=sanitized.payload_json,
            prev_hash=prev_hash,
        )
        row = AuditLedgerRow(
            seq=seq,
            occurred_at=sanitized.occurred_at,
            actor_id=sanitized.actor_id,
            tool_name=sanitized.tool_name,
            decision=sanitized.decision,
            payload_json=sanitized.payload_json,
            prev_hash=prev_hash,
            row_hash=row_hash,
        )
        self.rows.append(row)
        return row

    def verify(self) -> Any:
        """Verify the in-memory chain against its latest head checkpoint."""
        from patterns_harness.domain import LedgerCheckpoint
        from patterns_harness.guards.ledger import verify_chain

        ckpt = (
            LedgerCheckpoint(last_seq=self.rows[-1].seq, head_hash=self.rows[-1].row_hash)
            if self.rows
            else None
        )
        return verify_chain(self.rows, expected_checkpoint=ckpt)
