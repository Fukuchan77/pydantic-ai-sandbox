"""Smoke, toolchain, hermetic-guard, and domain-model tests for the harness lane."""

from __future__ import annotations

import importlib
import importlib.metadata
import math
import socket
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from patterns_harness.domain import (
    GENESIS_HASH,
    ApprovalGateResult,
    ApprovalPolicy,
    AuditLedgerInput,
    AuditLedgerRow,
    AuditLedgerStore,
    AuthzDecision,
    ChainVerificationResult,
    CheckpointError,
    CheckpointRegressionError,
    CheckpointStore,
    Clock,
    CumulativeDecision,
    CumulativePolicy,
    HarnessError,
    HarnessExecutionResult,
    LedgerCheckpoint,
    LedgerConnection,
    LedgerCursor,
    McpToolDefinition,
    PiiLeakError,
    PinVerificationResult,
    PolicyEvaluator,
    SanitizedAuditInput,
    ToolCallRequest,
)
from tests.support import NetworkReachError
from tests.support.fakes import FakeClock

SIBLING_LANES = frozenset(
    {
        "patterns_pydantic_ai",
        "patterns_beeai",
        "patterns_llamaindex",
        "patterns_rag",
        "patterns_sse",
        "patterns_hitl",
        "patterns_deep_research",
        "patterns_rate_limit",
    }
)


def _version_tuple(dist: str) -> tuple[int, ...]:
    raw = importlib.metadata.version(dist)
    parts: list[int] = []
    for segment in raw.split(".")[:3]:
        digits = "".join(ch for ch in segment if ch.isdigit())
        if digits:
            parts.append(int(digits))
    return tuple(parts)


def test_runs_on_python_314_or_later() -> None:
    assert sys.version_info >= (3, 14)


def test_dependency_floors_are_satisfied() -> None:
    assert _version_tuple("pydantic") >= (2, 0)
    assert _version_tuple("cedarpy") >= (4, 1, 0)
    assert _version_tuple("psycopg") >= (3, 3, 0)


def test_imports_four_layers_without_sibling_lanes() -> None:
    for module_name in (
        "patterns_harness",
        "patterns_harness.domain",
        "patterns_harness.guards",
        "patterns_harness.adapters",
        "patterns_harness.orchestration",
    ):
        importlib.import_module(module_name)
    assert not (SIBLING_LANES & set(sys.modules))


def test_block_network_guard_is_not_vacuous() -> None:
    with pytest.raises(NetworkReachError):
        socket.getaddrinfo("example.com", 443)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(NetworkReachError):
            sock.connect(("127.0.0.1", 5432))
        with pytest.raises(NetworkReachError):
            sock.connect_ex(("127.0.0.1", 5432))
    finally:
        sock.close()


def test_domain_public_exports_and_genesis_hash() -> None:
    import patterns_harness.domain as domain_pkg

    expected_exports = {
        "GENESIS_HASH",
        "JsonScalar",
        "JsonValue",
        "ToolCallRequest",
        "AuthzDecision",
        "ApprovalGateResult",
        "CumulativePolicy",
        "CumulativeDecision",
        "McpToolDefinition",
        "PinVerificationResult",
        "AuditLedgerInput",
        "SanitizedAuditInput",
        "AuditLedgerRow",
        "LedgerCheckpoint",
        "ChainVerificationResult",
        "HarnessExecutionResult",
        "Clock",
        "PolicyEvaluator",
        "ApprovalPolicy",
        "AuditLedgerStore",
        "CheckpointStore",
        "LedgerConnection",
        "LedgerCursor",
        "HarnessError",
        "PiiLeakError",
        "CheckpointError",
        "CheckpointRegressionError",
    }
    assert expected_exports.issubset(set(domain_pkg.__all__))
    assert GENESIS_HASH == "0" * 64
    assert issubclass(PiiLeakError, HarnessError)
    assert issubclass(CheckpointError, HarnessError)
    assert issubclass(CheckpointRegressionError, CheckpointError)
    for proto in (
        Clock,
        PolicyEvaluator,
        ApprovalPolicy,
        AuditLedgerStore,
        CheckpointStore,
        LedgerConnection,
        LedgerCursor,
    ):
        assert proto is not None


def test_models_are_frozen_and_forbid_extra_fields() -> None:
    req = ToolCallRequest(
        user_id="alice",
        user_role="support",
        tool_name="refund",
        resource_id="ord-1",
        amount_minor=100,
        arguments={"recipient_in_allowlist": True, "note": "ok", "retries": 1},
    )
    with pytest.raises(ValidationError):
        req.user_id = "bob"  # type: ignore[misc]

    bad_kwargs: dict[str, Any] = {
        "user_id": "alice",
        "user_role": "support",
        "tool_name": "refund",
        "resource_id": "ord-1",
        "amount_minor": 100,
        "unexpected": "nope",
    }
    with pytest.raises(ValidationError):
        ToolCallRequest(**bad_kwargs)


def test_tool_call_request_validation_boundaries() -> None:
    with pytest.raises(ValidationError):
        ToolCallRequest(
            user_id="",
            user_role="support",
            tool_name="refund",
            resource_id="ord-1",
            amount_minor=100,
        )
    with pytest.raises(ValidationError):
        ToolCallRequest(
            user_id="alice",
            user_role="support",
            tool_name="",
            resource_id="ord-1",
            amount_minor=100,
        )
    for bad_amount in (True, False, 12.5, -1):
        with pytest.raises(ValidationError):
            ToolCallRequest(
                user_id="alice",
                user_role="support",
                tool_name="refund",
                resource_id="ord-1",
                amount_minor=bad_amount,  # type: ignore[arg-type]
            )
    with pytest.raises(ValidationError):
        ToolCallRequest(
            user_id="alice",
            user_role="support",
            tool_name="refund",
            resource_id="ord-1",
            amount_minor=10,
            arguments={"rate": 1.25},  # type: ignore[dict-item]
        )


def test_cumulative_policy_validation_boundaries() -> None:
    valid = CumulativePolicy(window_seconds=60.0, max_sum_minor=1000, max_count=5)
    assert valid.window_seconds == 60.0
    assert CumulativePolicy(window_seconds=60, max_sum_minor=0).max_sum_minor == 0
    assert CumulativePolicy(window_seconds=60, max_count=1).max_count == 1

    for bad_window in (0.0, -5.0, math.nan, math.inf, -math.inf):
        with pytest.raises(ValidationError):
            CumulativePolicy(window_seconds=bad_window, max_count=1)
    with pytest.raises(ValidationError):
        CumulativePolicy(window_seconds=60.0, max_sum_minor=-1)
    with pytest.raises(ValidationError):
        CumulativePolicy(window_seconds=60.0, max_count=0)
    with pytest.raises(ValidationError):
        CumulativePolicy(window_seconds=60.0)


def test_mcp_tool_definition_and_json_value_boundaries() -> None:
    tool = McpToolDefinition.model_validate(
        {
            "name": "refund",
            "description": "Issue refund",
            "inputSchema": {
                "type": "object",
                "properties": {"amount": {"type": "integer", "minimum": 0}},
                "required": ["amount"],
                "nullable": None,
                "flag": True,
                "ratio": 0.5,
            },
        }
    )
    assert tool.name == "refund"
    assert tool.input_schema["type"] == "object"

    with pytest.raises(ValidationError):
        McpToolDefinition(name="", description="x", inputSchema={})

    by_name = McpToolDefinition.model_validate(
        {"name": "refund", "description": "x", "input_schema": {}}
    )
    assert by_name.input_schema == {}

    for bad_schema in (
        {"x": math.nan},
        {"x": math.inf},
        {"nested": [-math.inf]},
        {"obj": object()},
        {"raw": b"bytes"},
        {"set_val": {1, 2}},
    ):
        with pytest.raises(ValidationError):
            McpToolDefinition(name="refund", description="x", inputSchema=bad_schema)  # type: ignore[arg-type]


def test_audit_models_and_hash_boundaries() -> None:
    aware = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    naive = datetime(2026, 12, 6, 12, 0, 0)
    good_hash = "a" * 64

    entry = AuditLedgerInput(
        occurred_at=aware,
        actor_id="alice",
        tool_name="refund",
        decision="allowed",
        payload={"ok": True, "nested": [1, "x", None, 2.5]},
    )
    assert entry.actor_id == "alice"

    for bad_payload in ({"nan": math.nan}, {"inf": math.inf}, {"obj": object()}):
        with pytest.raises(ValidationError):
            AuditLedgerInput(
                occurred_at=aware,
                actor_id="alice",
                tool_name="refund",
                decision="allowed",
                payload=bad_payload,  # type: ignore[arg-type]
            )

    with pytest.raises(ValidationError):
        AuditLedgerInput(
            occurred_at=naive,
            actor_id="alice",
            tool_name="refund",
            decision="allowed",
            payload={},
        )
    with pytest.raises(ValidationError):
        SanitizedAuditInput(
            occurred_at=naive,
            actor_id="alice",
            tool_name="refund",
            decision="allowed",
            payload_json="{}",
        )
    with pytest.raises(ValidationError):
        AuditLedgerRow(
            seq=1,
            occurred_at=naive,
            actor_id="alice",
            tool_name="refund",
            decision="allowed",
            payload_json="{}",
            prev_hash=GENESIS_HASH,
            row_hash=good_hash,
        )

    for bad_hash in ("A" * 64, "a" * 63, "g" * 64, "not-a-hash"):
        with pytest.raises(ValidationError):
            PinVerificationResult(
                allowed=False,
                tool_name="refund",
                actual_hash=bad_hash,
                expected_hash=None,
                reason="unpinned",
            )
        with pytest.raises(ValidationError):
            AuditLedgerRow(
                seq=1,
                occurred_at=aware,
                actor_id="alice",
                tool_name="refund",
                decision="allowed",
                payload_json="{}",
                prev_hash=bad_hash,
                row_hash=good_hash,
            )
        with pytest.raises(ValidationError):
            AuditLedgerRow(
                seq=1,
                occurred_at=aware,
                actor_id="alice",
                tool_name="refund",
                decision="allowed",
                payload_json="{}",
                prev_hash=GENESIS_HASH,
                row_hash=bad_hash,
            )
        with pytest.raises(ValidationError):
            LedgerCheckpoint(last_seq=1, head_hash=bad_hash)

    # expected_hash intentionally permits malformed strings for reason="invalid_pin"
    invalid_pin = PinVerificationResult(
        allowed=False,
        tool_name="refund",
        actual_hash=good_hash,
        expected_hash="NOT_A_VALID_HEX_PIN",
        reason="invalid_pin",
    )
    assert invalid_pin.expected_hash == "NOT_A_VALID_HEX_PIN"

    with pytest.raises(ValidationError):
        AuditLedgerRow(
            seq=0,
            occurred_at=aware,
            actor_id="alice",
            tool_name="refund",
            decision="allowed",
            payload_json="{}",
            prev_hash=GENESIS_HASH,
            row_hash=good_hash,
        )
    with pytest.raises(ValidationError):
        LedgerCheckpoint(last_seq=-1, head_hash=GENESIS_HASH)

    # Sanity-construct remaining result models
    row = AuditLedgerRow(
        seq=1,
        occurred_at=aware,
        actor_id="alice",
        tool_name="refund",
        decision="allowed",
        payload_json="{}",
        prev_hash=GENESIS_HASH,
        row_hash=good_hash,
    )
    res = HarnessExecutionResult(
        outcome="allowed",
        blocked_by=None,
        pin_result=PinVerificationResult(
            allowed=True,
            tool_name="refund",
            actual_hash=good_hash,
            expected_hash=good_hash,
            reason="matched",
        ),
        authz_decision=AuthzDecision(allowed=True, decision="allow"),
        cumulative_decision=CumulativeDecision(allowed=True, window_sum_minor=100, window_count=1),
        approval_result=ApprovalGateResult(needs_approval=False, status="not_required"),
        audit_row=row,
    )
    assert res.outcome == "allowed"
    assert ChainVerificationResult(valid=True, checked_rows=1).valid is True


def test_fake_clock_advances_deterministically() -> None:
    t0 = datetime(2026, 12, 6, 9, 0, 0, tzinfo=UTC)
    clock = FakeClock(t0)
    assert clock() == t0
    t1 = clock.advance(30)
    assert t1 == t0 + timedelta(seconds=30)
    assert clock() == t1
    t2 = clock.advance(timedelta(minutes=2))
    assert t2 == t0 + timedelta(seconds=150)
    assert clock() == t2
