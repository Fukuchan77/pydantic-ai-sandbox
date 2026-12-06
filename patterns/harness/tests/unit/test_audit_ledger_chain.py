"""H-4 (R4.1) unit tests: hash chain verification and FileCheckpointStore."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from typing import TYPE_CHECKING

import pytest

from patterns_harness.adapters.checkpoint_store import FileCheckpointStore
from patterns_harness.domain import (
    GENESIS_HASH,
    AuditLedgerRow,
    CheckpointError,
    CheckpointRegressionError,
    LedgerCheckpoint,
)
from patterns_harness.guards.ledger import compute_row_hash, verify_chain

if TYPE_CHECKING:
    from pathlib import Path


def _build_chain(seqs: tuple[int, ...] = (1, 2, 3)) -> list[AuditLedgerRow]:
    rows: list[AuditLedgerRow] = []
    prev_hash = GENESIS_HASH
    base_ts = datetime(2026, 12, 6, 10, 0, 0, tzinfo=UTC)
    for idx, seq in enumerate(seqs):
        ts = base_ts + timedelta(seconds=idx)
        payload_json = f'{{"step":{seq}}}'
        row_hash = compute_row_hash(
            seq=seq,
            occurred_at=ts,
            actor_id="alice",
            tool_name="refund",
            decision="allowed",
            payload_json=payload_json,
            prev_hash=prev_hash,
        )
        rows.append(
            AuditLedgerRow(
                seq=seq,
                occurred_at=ts,
                actor_id="alice",
                tool_name="refund",
                decision="allowed",
                payload_json=payload_json,
                prev_hash=prev_hash,
                row_hash=row_hash,
            )
        )
        prev_hash = row_hash
    return rows


def test_compute_row_hash_normalizes_timezone_offsets_to_utc_microseconds() -> None:
    utc_ts = datetime(2026, 12, 6, 12, 30, 0, 123456, tzinfo=UTC)
    jst_ts = utc_ts.astimezone(timezone(timedelta(hours=9)))

    h_utc = compute_row_hash(
        seq=1,
        occurred_at=utc_ts,
        actor_id="alice",
        tool_name="refund",
        decision="allowed",
        payload_json="{}",
        prev_hash=GENESIS_HASH,
    )
    h_jst = compute_row_hash(
        seq=1,
        occurred_at=jst_ts,
        actor_id="alice",
        tool_name="refund",
        decision="allowed",
        payload_json="{}",
        prev_hash=GENESIS_HASH,
    )
    assert h_utc == h_jst
    assert len(h_utc) == 64

    with pytest.raises(ValueError, match="timezone-aware"):
        compute_row_hash(
            seq=1,
            occurred_at=datetime(2026, 12, 6, 12, 30, 0),
            actor_id="alice",
            tool_name="refund",
            decision="allowed",
            payload_json="{}",
            prev_hash=GENESIS_HASH,
        )


def test_verify_chain_accepts_empty_and_bigserial_gap_chains() -> None:
    assert verify_chain([], expected_checkpoint=None).valid is True
    empty_ckpt = LedgerCheckpoint(last_seq=0, head_hash=GENESIS_HASH)
    assert verify_chain([], expected_checkpoint=empty_ckpt).valid is True

    # BIGSERIAL rollback creates a legitimate gap (1 -> 4 -> 7) while remaining strictly monotonic.
    gapped = _build_chain((1, 4, 7))
    ckpt = LedgerCheckpoint(last_seq=7, head_hash=gapped[-1].row_hash)
    res = verify_chain(gapped, expected_checkpoint=ckpt)
    assert res.valid is True
    assert res.checked_rows == 3
    assert res.failure_seq is None
    assert res.failure_reason is None


def test_verify_chain_detects_genesis_order_delete_edit_reorder_and_truncation() -> None:
    rows = _build_chain((1, 2, 3))
    ckpt = LedgerCheckpoint(last_seq=3, head_hash=rows[-1].row_hash)

    # 1. Genesis mismatch
    bad_genesis = [rows[0].model_copy(update={"prev_hash": "f" * 64}), rows[1], rows[2]]
    r_gen = verify_chain(bad_genesis, expected_checkpoint=ckpt)
    assert r_gen.valid is False
    assert r_gen.failure_seq == 1
    assert r_gen.failure_reason == "genesis_mismatch"

    # 2. Sequence order invalid (duplicate or reversed seq)
    reordered = [rows[0], rows[2], rows[1]]
    r_ord = verify_chain(reordered, expected_checkpoint=ckpt)
    assert r_ord.valid is False
    assert r_ord.failure_reason in {"prev_hash_mismatch", "sequence_order_invalid"}

    dup_seq = [
        rows[0],
        rows[1].model_copy(update={"seq": 1}),
        rows[2],
    ]
    r_dup = verify_chain(dup_seq, expected_checkpoint=ckpt)
    assert r_dup.valid is False
    assert r_dup.failure_seq == 1
    assert r_dup.failure_reason == "sequence_order_invalid"

    # 3. Middle deletion -> prev_hash_mismatch on row 3
    middle_deleted = [rows[0], rows[2]]
    r_mid = verify_chain(middle_deleted, expected_checkpoint=ckpt)
    assert r_mid.valid is False
    assert r_mid.failure_seq == 3
    assert r_mid.failure_reason == "prev_hash_mismatch"

    # 4. Row edit -> row_hash_mismatch on row 2
    edited = [rows[0], rows[1].model_copy(update={"decision": "tampered"}), rows[2]]
    r_edit = verify_chain(edited, expected_checkpoint=ckpt)
    assert r_edit.valid is False
    assert r_edit.failure_seq == 2
    assert r_edit.failure_reason == "row_hash_mismatch"

    # 5. Tail truncation (last row deleted) -> caught by expected_checkpoint
    r_tail = verify_chain(rows[:-1], expected_checkpoint=ckpt)
    assert r_tail.valid is False
    assert r_tail.failure_seq == 3
    assert r_tail.failure_reason == "tail_truncated_or_head_mismatch"

    # 6. Full table wipe -> caught by expected_checkpoint
    r_wipe = verify_chain([], expected_checkpoint=ckpt)
    assert r_wipe.valid is False
    assert r_wipe.failure_seq == 3
    assert r_wipe.failure_reason == "tail_truncated_or_head_mismatch"

    # 7. Missing checkpoint on non-empty ledger -> fail-closed checkpoint_missing
    r_missing = verify_chain(rows, expected_checkpoint=None)
    assert r_missing.valid is False
    assert r_missing.failure_seq == 3
    assert r_missing.failure_reason == "checkpoint_missing"


def test_file_checkpoint_store_roundtrip_monotonicity_and_corruption(tmp_path: Path) -> None:
    ckpt_path = tmp_path / "anchors" / "ledger.checkpoint.json"
    store = FileCheckpointStore(ckpt_path)
    assert store.load() is None

    c1 = LedgerCheckpoint(last_seq=1, head_hash="1" * 64)
    c2 = LedgerCheckpoint(last_seq=2, head_hash="2" * 64)
    store.save(c1)
    assert store.load() == c1
    # Idempotent re-save of identical checkpoint is allowed.
    store.save(c1)
    store.save(c2)
    assert store.load() == c2

    # Regression to older last_seq is rejected.
    with pytest.raises(CheckpointRegressionError):
        store.save(c1)

    # Forking same last_seq with different head_hash is rejected.
    forked = LedgerCheckpoint(last_seq=2, head_hash="f" * 64)
    with pytest.raises(CheckpointRegressionError):
        store.save(forked)

    # Corrupt JSON fails closed with CheckpointError.
    ckpt_path.write_text("{corrupt json", encoding="utf-8")
    with pytest.raises(CheckpointError):
        store.load()

    # Schema violation fails closed with CheckpointError.
    ckpt_path.write_text('{"last_seq": -5, "head_hash": "bad"}', encoding="utf-8")
    with pytest.raises(CheckpointError):
        store.load()

    # Unreadable path (directory where file expected) fails closed with CheckpointError.
    dir_as_file = tmp_path / "dir_ckpt"
    dir_as_file.mkdir()
    with pytest.raises(CheckpointError):
        FileCheckpointStore(dir_as_file).load()

    # Unreadable lock path (directory where .lock expected) fails closed with CheckpointError.
    bad_lock_ckpt = tmp_path / "bad_lock.checkpoint.json"
    bad_lock_ckpt.write_text(c2.model_dump_json(), encoding="utf-8")
    (tmp_path / "bad_lock.checkpoint.json.lock").mkdir()
    with pytest.raises(CheckpointError):
        FileCheckpointStore(bad_lock_ckpt).load()

    # Read-only lock file works under LOCK_SH for read-only verifier mounts.
    ro_ckpt = tmp_path / "ro.checkpoint.json"
    ro_store = FileCheckpointStore(ro_ckpt)
    ro_store.save(c2)
    ro_lock = tmp_path / "ro.checkpoint.json.lock"
    ro_lock.chmod(0o444)
    try:
        assert ro_store.load() == c2
    finally:
        ro_lock.chmod(0o644)


def test_file_checkpoint_store_flock_prevents_concurrent_stale_writer_regression(
    tmp_path: Path,
) -> None:
    ckpt_path = tmp_path / "concurrent.checkpoint.json"
    started_stale = threading.Event()
    c_newer = LedgerCheckpoint(last_seq=2, head_hash="2" * 64)
    c_stale = LedgerCheckpoint(last_seq=1, head_hash="1" * 64)

    def _stale_hook() -> None:
        started_stale.set()
        # Wide window between read-check and atomic replace: without flock(LOCK_EX),
        # c_newer finishes first and c_stale overwrites it backwards to seq=1.
        time.sleep(0.05)

    stale_store = FileCheckpointStore(ckpt_path, before_write_hook=_stale_hook)
    newer_store = FileCheckpointStore(ckpt_path)

    def _write_stale() -> str:
        try:
            stale_store.save(c_stale)
        except CheckpointRegressionError:
            return "rejected"
        return "saved"

    def _write_newer() -> str:
        started_stale.wait(timeout=2.0)
        newer_store.save(c_newer)
        return "saved"

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_stale = pool.submit(_write_stale)
        f_newer = pool.submit(_write_newer)
        r_stale = f_stale.result()
        r_newer = f_newer.result()

    assert r_newer == "saved"
    assert r_stale in {"saved", "rejected"}
    # Crucially, final persisted checkpoint MUST NEVER regress below c_newer (seq=2).
    final = newer_store.load()
    assert final == c_newer


def test_validate_sql_identifier_and_composed_ddl_rejects_sqli_and_overlength() -> None:
    from psycopg import sql

    from patterns_harness.adapters.postgres_ledger import (
        PostgresAuditLedger,
        provision_audit_ledger,
        validate_sql_identifier,
    )
    from patterns_harness.guards.pii import PiiMasker
    from tests.support.fakes import FakeLedgerConnection, InMemoryCheckpointStore

    assert validate_sql_identifier("audit_ledger", max_length=55) == "audit_ledger"
    assert validate_sql_identifier("a" * 55, max_length=55) == "a" * 55
    assert validate_sql_identifier("r" * 63, max_length=63) == "r" * 63

    for bad_ident in (
        "",
        "1bad",
        "BadCase",
        "audit; DROP TABLE users;--",
        "audit-ledger",
        "a" * 56,
    ):
        with pytest.raises(ValueError, match="identifier"):
            validate_sql_identifier(bad_ident, max_length=55)

    with pytest.raises(ValueError, match="identifier"):
        validate_sql_identifier("r" * 64, max_length=63)

    # SQLi identifier rejected BEFORE cursor execution
    conn = FakeLedgerConnection()
    with pytest.raises(ValueError, match="identifier"):
        provision_audit_ledger(conn, app_role="app; DROP TABLE x", table_name="audit_ledger")
    assert conn.executed_queries == []

    with pytest.raises(ValueError, match="identifier"):
        PostgresAuditLedger(
            conn,
            pii_masker=PiiMasker(),
            checkpoint_store=InMemoryCheckpointStore(),
            table_name="t" * 56,
        )
    assert conn.executed_queries == []

    # Valid provisioning uses psycopg.sql.Composed exclusively
    provision_audit_ledger(conn, app_role="harness_app", table_name="audit_ledger")
    assert conn.commits == 1
    assert len(conn.executed_queries) == 5
    assert all(isinstance(q, sql.Composed) for q, _ in conn.executed_queries)
    joined_sql = "\n".join(conn.rendered_sql)
    assert "REVOKE ALL ON TABLE" in joined_sql
    assert "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE" in joined_sql
    assert "GRANT INSERT, SELECT ON TABLE" in joined_sql
    assert "GRANT USAGE, SELECT ON SEQUENCE" in joined_sql


def test_postgres_audit_ledger_offline_append_verify_pii_lock_and_checkpoint_failures() -> None:
    from psycopg import sql

    from patterns_harness.adapters.postgres_ledger import PostgresAuditLedger
    from patterns_harness.domain import AuditLedgerInput, PiiLeakError
    from patterns_harness.guards.pii import PiiMasker
    from tests.support.fakes import FakeLedgerConnection, InMemoryCheckpointStore

    conn = FakeLedgerConnection()
    ckpt_store = InMemoryCheckpointStore()
    ledger = PostgresAuditLedger(conn, pii_masker=PiiMasker(), checkpoint_store=ckpt_store)
    ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)

    row1 = ledger.append(
        AuditLedgerInput(
            occurred_at=ts,
            actor_id="alice@example.com",
            tool_name="refund",
            decision="allowed",
            payload={"amount": 100},
        )
    )
    row2 = ledger.append(
        AuditLedgerInput(
            occurred_at=ts + timedelta(seconds=1),
            actor_id="bob",
            tool_name="refund",
            decision="denied",
            payload={"reason": "limit"},
        )
    )

    assert row1.seq == 1
    assert row1.actor_id == "[REDACTED:EMAIL]"
    assert row1.prev_hash == GENESIS_HASH
    assert row2.seq == 2
    assert row2.prev_hash == row1.row_hash
    assert ckpt_store.checkpoint == LedgerCheckpoint(last_seq=2, head_hash=row2.row_hash)
    assert len(conn.lock_statements) == 2
    assert all("pg_advisory_xact_lock" in stmt for stmt in conn.lock_statements)
    assert all(isinstance(q, sql.Composed) for q, _ in conn.executed_queries)

    v_ok = ledger.verify()
    assert v_ok.valid is True
    assert v_ok.checked_rows == 2

    # Residual PII blocks BEFORE touching DB (0 queries executed)
    broken_conn = FakeLedgerConnection()
    broken_ledger = PostgresAuditLedger(
        broken_conn,
        pii_masker=PiiMasker(sanitizer=lambda s: s),
        checkpoint_store=InMemoryCheckpointStore(),
    )
    with pytest.raises(PiiLeakError):
        broken_ledger.append(
            AuditLedgerInput(
                occurred_at=ts,
                actor_id="alice@example.com",
                tool_name="refund",
                decision="allowed",
                payload={},
            )
        )
    assert broken_conn.executed_queries == []
    assert broken_conn.commits == 0

    # DB insert error rolls back cleanly
    err_conn = FakeLedgerConnection(fail_on_insert=True)
    err_ledger = PostgresAuditLedger(
        err_conn,
        pii_masker=PiiMasker(),
        checkpoint_store=InMemoryCheckpointStore(),
    )
    with pytest.raises(RuntimeError, match="insert failure"):
        err_ledger.append(
            AuditLedgerInput(
                occurred_at=ts,
                actor_id="alice",
                tool_name="refund",
                decision="allowed",
                payload={},
            )
        )
    assert err_conn.rollbacks == 1
    assert err_conn.commits == 0

    # Checkpoint save failure after COMMIT loud-fails (propagates CheckpointError)
    save_fail_ckpt = InMemoryCheckpointStore(fail_on_save=True)
    save_fail_ledger = PostgresAuditLedger(
        FakeLedgerConnection(),
        pii_masker=PiiMasker(),
        checkpoint_store=save_fail_ckpt,
    )
    with pytest.raises(CheckpointError):
        save_fail_ledger.append(
            AuditLedgerInput(
                occurred_at=ts,
                actor_id="alice",
                tool_name="refund",
                decision="allowed",
                payload={},
            )
        )

    # Checkpoint load failure on verify() fails closed with checkpoint_unavailable
    ckpt_store.fail_on_load = True
    v_unavail = ledger.verify()
    assert v_unavail.valid is False
    assert v_unavail.failure_reason == "checkpoint_unavailable"
    assert v_unavail.failure_seq == 2
