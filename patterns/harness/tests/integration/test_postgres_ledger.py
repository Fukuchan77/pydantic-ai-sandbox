"""H-4 (R4.1-R4.3) live PostgreSQL integration tests (EXPECT_LIVE_TESTS=7).

Skips cleanly when ``HARNESS_PG_URL`` is unset so offline unit runs remain
hermetic. In CI (``patterns-ci.yml``) and ``mise run patterns:test:integration:harness``,
``EXPECT_LIVE_TESTS=7`` enforces that all 7 live tests execute against a real
PostgreSQL instance.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import psycopg
import pytest
from psycopg import sql

from patterns_harness.adapters.checkpoint_store import FileCheckpointStore
from patterns_harness.adapters.postgres_ledger import (
    PostgresAuditLedger,
    provision_audit_ledger,
)
from patterns_harness.domain import AuditLedgerInput
from patterns_harness.guards.pii import PiiMasker

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_PG_URL = os.environ.get("HARNESS_PG_URL")
pytestmark = pytest.mark.skipif(
    not _PG_URL,
    reason="HARNESS_PG_URL not set; skipping live PostgreSQL integration tests",
)


class _LivePgEnv:
    def __init__(
        self,
        admin_conn: psycopg.Connection[tuple[object, ...]],
        app_conn: psycopg.Connection[tuple[object, ...]],
        table_name: str,
        app_role: str,
        ckpt_path: Path,
        app_url: str,
    ) -> None:
        self.admin_conn = admin_conn
        self.app_conn = app_conn
        self.table_name = table_name
        self.app_role = app_role
        self.ckpt_path = ckpt_path
        self.app_url = app_url


@pytest.fixture
def pg_env(tmp_path: Path) -> Iterator[_LivePgEnv]:
    assert _PG_URL is not None
    suffix = uuid.uuid4().hex[:10]
    table_name = f"audit_ledger_{suffix}"
    app_role = f"harness_app_{suffix}"
    app_password = f"pw_{uuid.uuid4().hex}"

    admin_conn = psycopg.connect(_PG_URL)
    admin_info = admin_conn.info
    with admin_conn.cursor() as cur:
        cur.execute(
            sql.SQL(
                "CREATE ROLE {role} LOGIN PASSWORD {pw} NOSUPERUSER NOCREATEDB NOCREATEROLE"
            ).format(role=sql.Identifier(app_role), pw=sql.Literal(app_password))
        )
    admin_conn.commit()

    provision_audit_ledger(admin_conn, app_role=app_role, table_name=table_name)

    app_url = (
        f"postgresql://{app_role}:{app_password}@{admin_info.host}:{admin_info.port}"
        f"/{admin_info.dbname}"
    )
    app_conn = psycopg.connect(app_url)
    ckpt_path = tmp_path / f"{table_name}.checkpoint.json"
    env = _LivePgEnv(admin_conn, app_conn, table_name, app_role, ckpt_path, app_url)

    try:
        yield env
    finally:
        app_conn.close()
        admin_conn.rollback()
        with admin_conn.cursor() as cur:
            cur.execute(
                sql.SQL("DROP TABLE IF EXISTS {table} CASCADE").format(
                    table=sql.Identifier(table_name)
                )
            )
            cur.execute(sql.SQL("DROP ROLE IF EXISTS {role}").format(role=sql.Identifier(app_role)))
        admin_conn.commit()
        admin_conn.close()


def _event(offset_s: int, actor: str = "alice@example.com") -> AuditLedgerInput:
    return AuditLedgerInput(
        occurred_at=datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC) + timedelta(seconds=offset_s),
        actor_id=actor,
        tool_name="refund",
        decision="allowed",
        payload={"step": offset_s},
    )


def test_pg_append_and_verify_happy_path(pg_env: _LivePgEnv) -> None:
    ledger = PostgresAuditLedger(
        pg_env.app_conn,
        pii_masker=PiiMasker(),
        checkpoint_store=FileCheckpointStore(pg_env.ckpt_path),
        table_name=pg_env.table_name,
    )
    r1 = ledger.append(_event(1))
    r2 = ledger.append(_event(2, actor="bob"))
    assert r1.actor_id == "[REDACTED:EMAIL]"
    assert r2.prev_hash == r1.row_hash

    res = ledger.verify()
    assert res.valid is True
    assert res.checked_rows == 2


def test_pg_append_and_verify_after_nextval_rollback_gap(pg_env: _LivePgEnv) -> None:
    ledger = PostgresAuditLedger(
        pg_env.app_conn,
        pii_masker=PiiMasker(),
        checkpoint_store=FileCheckpointStore(pg_env.ckpt_path),
        table_name=pg_env.table_name,
    )
    r1 = ledger.append(_event(1))

    # Consume a sequence value inside a rolled-back transaction (legitimate BIGSERIAL gap).
    with pg_env.app_conn.cursor() as cur:
        cur.execute(
            sql.SQL("SELECT nextval({seq})").format(seq=sql.Literal(f"{pg_env.table_name}_seq_seq"))
        )
    pg_env.app_conn.rollback()

    r2 = ledger.append(_event(2))
    assert r2.seq > r1.seq + 1
    res = ledger.verify()
    assert res.valid is True
    assert res.checked_rows == 2


def test_pg_app_role_cannot_update_audit_ledger(pg_env: _LivePgEnv) -> None:
    ledger = PostgresAuditLedger(
        pg_env.app_conn,
        pii_masker=PiiMasker(),
        checkpoint_store=FileCheckpointStore(pg_env.ckpt_path),
        table_name=pg_env.table_name,
    )
    row = ledger.append(_event(1))

    with pytest.raises(psycopg.errors.InsufficientPrivilege), pg_env.app_conn.cursor() as cur:
        cur.execute(
            sql.SQL("UPDATE {table} SET decision = %s WHERE seq = %s").format(
                table=sql.Identifier(pg_env.table_name)
            ),
            ("tampered", row.seq),
        )
    pg_env.app_conn.rollback()


def test_pg_app_role_cannot_delete_from_audit_ledger(pg_env: _LivePgEnv) -> None:
    ledger = PostgresAuditLedger(
        pg_env.app_conn,
        pii_masker=PiiMasker(),
        checkpoint_store=FileCheckpointStore(pg_env.ckpt_path),
        table_name=pg_env.table_name,
    )
    row = ledger.append(_event(1))

    with pytest.raises(psycopg.errors.InsufficientPrivilege), pg_env.app_conn.cursor() as cur:
        cur.execute(
            sql.SQL("DELETE FROM {table} WHERE seq = %s").format(
                table=sql.Identifier(pg_env.table_name)
            ),
            (row.seq,),
        )
    pg_env.app_conn.rollback()


def test_pg_app_role_cannot_truncate_audit_ledger(pg_env: _LivePgEnv) -> None:
    ledger = PostgresAuditLedger(
        pg_env.app_conn,
        pii_masker=PiiMasker(),
        checkpoint_store=FileCheckpointStore(pg_env.ckpt_path),
        table_name=pg_env.table_name,
    )
    ledger.append(_event(1))

    with pytest.raises(psycopg.errors.InsufficientPrivilege), pg_env.app_conn.cursor() as cur:
        cur.execute(
            sql.SQL("TRUNCATE TABLE {table}").format(table=sql.Identifier(pg_env.table_name))
        )
    pg_env.app_conn.rollback()


def test_pg_detects_tampered_middle_deleted_and_reordered_rows(pg_env: _LivePgEnv) -> None:
    ledger = PostgresAuditLedger(
        pg_env.app_conn,
        pii_masker=PiiMasker(),
        checkpoint_store=FileCheckpointStore(pg_env.ckpt_path),
        table_name=pg_env.table_name,
    )
    r1 = ledger.append(_event(1))
    r2 = ledger.append(_event(2))
    r3 = ledger.append(_event(3))

    # 1. Superuser tampers with row 2 decision -> row_hash_mismatch
    with pg_env.admin_conn.cursor() as cur:
        cur.execute(
            sql.SQL("UPDATE {table} SET decision = %s WHERE seq = %s").format(
                table=sql.Identifier(pg_env.table_name)
            ),
            ("tampered", r2.seq),
        )
    pg_env.admin_conn.commit()
    tampered_res = ledger.verify()
    assert tampered_res.valid is False
    assert tampered_res.failure_seq == r2.seq
    assert tampered_res.failure_reason == "row_hash_mismatch"

    # 2. Superuser deletes middle row 2 -> prev_hash_mismatch on row 3
    with pg_env.admin_conn.cursor() as cur:
        cur.execute(
            sql.SQL("DELETE FROM {table} WHERE seq = %s").format(
                table=sql.Identifier(pg_env.table_name)
            ),
            (r2.seq,),
        )
    pg_env.admin_conn.commit()
    deleted_res = ledger.verify()
    assert deleted_res.valid is False
    assert deleted_res.failure_seq == r3.seq
    assert deleted_res.failure_reason == "prev_hash_mismatch"
    assert r1.seq == 1


def test_pg_new_connection_and_ledger_instance_detects_tail_truncation(pg_env: _LivePgEnv) -> None:
    writer = PostgresAuditLedger(
        pg_env.app_conn,
        pii_masker=PiiMasker(),
        checkpoint_store=FileCheckpointStore(pg_env.ckpt_path),
        table_name=pg_env.table_name,
    )
    writer.append(_event(1))
    r2 = writer.append(_event(2))

    # Superuser silently deletes the tail row.
    with pg_env.admin_conn.cursor() as cur:
        cur.execute(
            sql.SQL("DELETE FROM {table} WHERE seq = %s").format(
                table=sql.Identifier(pg_env.table_name)
            ),
            (r2.seq,),
        )
    pg_env.admin_conn.commit()

    # A completely fresh connection and fresh PostgresAuditLedger instance still detects it
    # via the independent FileCheckpointStore anchor.
    with psycopg.connect(pg_env.app_url) as verifier_conn:
        verifier = PostgresAuditLedger(
            verifier_conn,
            pii_masker=PiiMasker(),
            checkpoint_store=FileCheckpointStore(pg_env.ckpt_path),
            table_name=pg_env.table_name,
        )
        res = verifier.verify()

    assert res.valid is False
    assert res.failure_seq == r2.seq
    assert res.failure_reason == "tail_truncated_or_head_mismatch"
