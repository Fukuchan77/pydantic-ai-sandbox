"""PostgreSQL append-only hash-chained audit ledger adapter (H-4, R4.1-R4.4)."""

from __future__ import annotations

import hashlib
import re
from typing import TYPE_CHECKING, Any

from psycopg import sql

from patterns_harness.domain import (
    GENESIS_HASH,
    AuditLedgerRow,
    ChainVerificationResult,
    CheckpointError,
    LedgerCheckpoint,
)
from patterns_harness.guards.ledger import compute_row_hash, verify_chain

if TYPE_CHECKING:
    from patterns_harness.domain import AuditLedgerInput, CheckpointStore, LedgerConnection
    from patterns_harness.guards.pii import PiiMasker

_SQL_IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
_MAX_TABLE_IDENT_LEN = 55  # Leaves 8 bytes for "_seq_seq" within PostgreSQL NAMEDATALEN (63).
_MAX_PG_IDENT_LEN = 63


def validate_sql_identifier(name: str, *, max_length: int = _MAX_PG_IDENT_LEN) -> str:
    """Strictly validate a PostgreSQL identifier before composing DDL or DML."""
    if not name or len(name) > max_length or not _SQL_IDENT_RE.fullmatch(name):
        msg = (
            f"invalid SQL identifier {name!r}: must match ^[a-z_][a-z0-9_]*$ "
            f"and length <= {max_length}"
        )
        raise ValueError(msg)
    return name


def _sequence_name_for_table(table_name: str) -> str:
    validated_table = validate_sql_identifier(table_name, max_length=_MAX_TABLE_IDENT_LEN)
    return validate_sql_identifier(f"{validated_table}_seq_seq", max_length=_MAX_PG_IDENT_LEN)


def _advisory_lock_key_for_table(table_name: str) -> int:
    digest = hashlib.sha256(f"patterns_harness:audit_ledger:{table_name}".encode()).digest()
    return int.from_bytes(digest[:8], byteorder="big") & ((1 << 63) - 1)


def provision_audit_ledger(
    admin_conn: LedgerConnection,
    *,
    app_role: str,
    table_name: str = "audit_ledger",
) -> None:
    """Create the append-only audit ledger table and restrict ``app_role`` to INSERT/SELECT."""
    validated_table = validate_sql_identifier(table_name, max_length=_MAX_TABLE_IDENT_LEN)
    validated_role = validate_sql_identifier(app_role, max_length=_MAX_PG_IDENT_LEN)
    validated_seq = _sequence_name_for_table(validated_table)

    table_id = sql.Identifier(validated_table)
    role_id = sql.Identifier(validated_role)
    seq_id = sql.Identifier(validated_seq)

    ddl_statements = (
        sql.SQL(
            "CREATE TABLE IF NOT EXISTS {table} ("
            "seq BIGSERIAL PRIMARY KEY, "
            "occurred_at TIMESTAMPTZ NOT NULL, "
            "actor_id TEXT NOT NULL, "
            "tool_name TEXT NOT NULL, "
            "decision TEXT NOT NULL, "
            "payload_json TEXT NOT NULL, "
            "prev_hash CHAR(64) NOT NULL, "
            "row_hash CHAR(64) NOT NULL, "
            "UNIQUE (prev_hash))"
        ).format(table=table_id),
        sql.SQL("REVOKE ALL ON TABLE {table} FROM PUBLIC").format(table=table_id),
        sql.SQL("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE {table} FROM {role}").format(
            table=table_id,
            role=role_id,
        ),
        sql.SQL("GRANT INSERT, SELECT ON TABLE {table} TO {role}").format(
            table=table_id,
            role=role_id,
        ),
        sql.SQL("GRANT USAGE, SELECT ON SEQUENCE {seq} TO {role}").format(
            seq=seq_id,
            role=role_id,
        ),
    )

    with admin_conn.cursor() as cur:
        for stmt in ddl_statements:
            cur.execute(stmt)
    admin_conn.commit()


class PostgresAuditLedger:
    """Append-only hash-chained audit ledger backed by PostgreSQL and a CheckpointStore."""

    def __init__(
        self,
        conn: LedgerConnection,
        *,
        pii_masker: PiiMasker,
        checkpoint_store: CheckpointStore,
        table_name: str = "audit_ledger",
    ) -> None:
        self._table_name = validate_sql_identifier(table_name, max_length=_MAX_TABLE_IDENT_LEN)
        self._sequence_name = _sequence_name_for_table(self._table_name)
        self._table_id = sql.Identifier(self._table_name)
        self._advisory_lock_key = _advisory_lock_key_for_table(self._table_name)
        self._conn = conn
        self._pii_masker = pii_masker
        self._checkpoint_store = checkpoint_store

    def append(self, event: AuditLedgerInput) -> AuditLedgerRow:
        """Mask PII fail-closed, append under transaction advisory lock, commit, and anchor checkpoint."""
        sanitized = self._pii_masker.sanitize_audit_input(event)

        # PostgreSQL LOCK TABLE ... IN EXCLUSIVE MODE requires UPDATE/DELETE/TRUNCATE privileges,
        # which R4.2 intentionally revokes from app_role. Transaction-scoped advisory lock
        # serializes append() across sessions with INSERT/SELECT-only privileges.
        lock_stmt = sql.SQL("SELECT pg_advisory_xact_lock({lock_key}::bigint)").format(
            lock_key=sql.Literal(self._advisory_lock_key)
        )
        last_hash_stmt = sql.SQL("SELECT row_hash FROM {table} ORDER BY seq DESC LIMIT 1").format(
            table=self._table_id
        )
        nextval_stmt = sql.SQL("SELECT nextval({seq})").format(seq=sql.Literal(self._sequence_name))
        insert_stmt = sql.SQL(
            "INSERT INTO {table} "
            "(seq, occurred_at, actor_id, tool_name, decision, payload_json, prev_hash, row_hash) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
        ).format(table=self._table_id)

        try:
            with self._conn.cursor() as cur:
                cur.execute(lock_stmt)
                cur.execute(last_hash_stmt)
                last_row = cur.fetchone()
                prev_hash = str(last_row[0]) if last_row is not None else GENESIS_HASH

                cur.execute(nextval_stmt)
                seq_row = cur.fetchone()
                if seq_row is None:  # pragma: no cover — nextval always returns one row
                    msg = "sequence nextval returned no row"
                    raise RuntimeError(msg)
                seq = int(seq_row[0])

                row_hash = compute_row_hash(
                    seq=seq,
                    occurred_at=sanitized.occurred_at,
                    actor_id=sanitized.actor_id,
                    tool_name=sanitized.tool_name,
                    decision=sanitized.decision,
                    payload_json=sanitized.payload_json,
                    prev_hash=prev_hash,
                )
                cur.execute(
                    insert_stmt,
                    (
                        seq,
                        sanitized.occurred_at,
                        sanitized.actor_id,
                        sanitized.tool_name,
                        sanitized.decision,
                        sanitized.payload_json,
                        prev_hash,
                        row_hash,
                    ),
                )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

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
        self._checkpoint_store.save(LedgerCheckpoint(last_seq=row.seq, head_hash=row.row_hash))
        return row

    def fetch_all(self) -> list[AuditLedgerRow]:
        """Fetch all audit rows ordered by ascending ``seq``."""
        select_stmt = sql.SQL(
            "SELECT seq, occurred_at, actor_id, tool_name, decision, "
            "payload_json, prev_hash, row_hash FROM {table} ORDER BY seq ASC"
        ).format(table=self._table_id)

        with self._conn.cursor() as cur:
            cur.execute(select_stmt)
            raw_rows: list[tuple[Any, ...]] = cur.fetchall()

        return [
            AuditLedgerRow(
                seq=int(r[0]),
                occurred_at=r[1],
                actor_id=str(r[2]),
                tool_name=str(r[3]),
                decision=str(r[4]),
                payload_json=str(r[5]),
                prev_hash=str(r[6]),
                row_hash=str(r[7]),
            )
            for r in raw_rows
        ]

    def verify(self) -> ChainVerificationResult:
        """Fetch all rows and verify hash chain against the mandatory external checkpoint."""
        rows = self.fetch_all()
        try:
            checkpoint = self._checkpoint_store.load()
        except CheckpointError:
            return ChainVerificationResult(
                valid=False,
                checked_rows=len(rows),
                failure_seq=rows[-1].seq if rows else None,
                failure_reason="checkpoint_unavailable",
            )
        return verify_chain(rows, expected_checkpoint=checkpoint)
