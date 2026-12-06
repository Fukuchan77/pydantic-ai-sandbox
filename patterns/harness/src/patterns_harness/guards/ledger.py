"""Hash-chain calculation and tamper-evident verification logic (H-4, R4.1)."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from patterns_harness.domain import GENESIS_HASH, ChainVerificationResult

if TYPE_CHECKING:
    from collections.abc import Sequence

    from patterns_harness.domain import AuditLedgerRow, LedgerCheckpoint


def compute_row_hash(
    *,
    seq: int,
    occurred_at: datetime,
    actor_id: str,
    tool_name: str,
    decision: str,
    payload_json: str,
    prev_hash: str,
) -> str:
    """Compute canonical SHA-256 hex digest for a single audit ledger row."""
    if occurred_at.tzinfo is None or occurred_at.utcoffset() is None:
        msg = "occurred_at must be timezone-aware"
        raise ValueError(msg)

    canonical_record = {
        "actor_id": actor_id,
        "decision": decision,
        "occurred_at": occurred_at.astimezone(UTC).isoformat(timespec="microseconds"),
        "payload_json": payload_json,
        "prev_hash": prev_hash,
        "seq": seq,
        "tool_name": tool_name,
    }
    encoded = json.dumps(
        canonical_record,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _verify_empty_chain(
    expected_checkpoint: LedgerCheckpoint | None,
) -> ChainVerificationResult:
    if expected_checkpoint is None or (
        expected_checkpoint.last_seq == 0
        and hmac.compare_digest(expected_checkpoint.head_hash, GENESIS_HASH)
    ):
        return ChainVerificationResult(valid=True, checked_rows=0)
    return ChainVerificationResult(
        valid=False,
        checked_rows=0,
        failure_seq=expected_checkpoint.last_seq,
        failure_reason="tail_truncated_or_head_mismatch",
    )


def _check_single_row(
    row: AuditLedgerRow,
    prev_row: AuditLedgerRow | None,
) -> str | None:
    if prev_row is None:
        if not hmac.compare_digest(row.prev_hash, GENESIS_HASH):
            return "genesis_mismatch"
    else:
        if row.seq <= prev_row.seq:
            return "sequence_order_invalid"
        if not hmac.compare_digest(row.prev_hash, prev_row.row_hash):
            return "prev_hash_mismatch"

    expected_hash = compute_row_hash(
        seq=row.seq,
        occurred_at=row.occurred_at,
        actor_id=row.actor_id,
        tool_name=row.tool_name,
        decision=row.decision,
        payload_json=row.payload_json,
        prev_hash=row.prev_hash,
    )
    if not hmac.compare_digest(expected_hash, row.row_hash):
        return "row_hash_mismatch"
    return None


def verify_chain(
    rows: Sequence[AuditLedgerRow],
    *,
    expected_checkpoint: LedgerCheckpoint | None,
) -> ChainVerificationResult:
    """Verify hash-chain continuity, row integrity, and external checkpoint anchor."""
    if not rows:
        return _verify_empty_chain(expected_checkpoint)

    prev_row: AuditLedgerRow | None = None
    for idx, row in enumerate(rows):
        failure_reason = _check_single_row(row, prev_row)
        if failure_reason is not None:
            return ChainVerificationResult(
                valid=False,
                checked_rows=idx + 1,
                failure_seq=row.seq,
                failure_reason=failure_reason,
            )
        prev_row = row

    last_row = rows[-1]
    if expected_checkpoint is None:
        return ChainVerificationResult(
            valid=False,
            checked_rows=len(rows),
            failure_seq=last_row.seq,
            failure_reason="checkpoint_missing",
        )

    if last_row.seq != expected_checkpoint.last_seq or not hmac.compare_digest(
        last_row.row_hash, expected_checkpoint.head_hash
    ):
        return ChainVerificationResult(
            valid=False,
            checked_rows=len(rows),
            failure_seq=expected_checkpoint.last_seq,
            failure_reason="tail_truncated_or_head_mismatch",
        )

    return ChainVerificationResult(valid=True, checked_rows=len(rows))
