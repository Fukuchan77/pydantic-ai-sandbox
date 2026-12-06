"""H-1 unit tests: Cedar argument-level authorization and independent ApprovalGate."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import cedarpy
import pytest

from patterns_harness.adapters.cedar import CedarAuthorizer
from patterns_harness.adapters.files import load_schema_text, load_text_policies
from patterns_harness.domain import ToolCallRequest
from patterns_harness.guards.approval import ApprovalGate

LANE_ROOT = Path(__file__).resolve().parents[2]
POLICIES_DIR = LANE_ROOT / "policies"
SCHEMA_FILE = POLICIES_DIR / "schema.cedarschema.json"


def _make_request(
    *,
    user_id: str = "alice",
    user_role: str = "support",
    tool_name: str = "refund",
    resource_id: str = "ord-100",
    amount_minor: int = 10_000,
    recipient_in_allowlist: bool = True,
    extra_args: dict[str, str | int | bool] | None = None,
) -> ToolCallRequest:
    arguments: dict[str, str | int | bool] = {
        "recipient_in_allowlist": recipient_in_allowlist,
    }
    if extra_args:
        arguments.update(extra_args)
    return ToolCallRequest(
        user_id=user_id,
        user_role=user_role,
        tool_name=tool_name,
        resource_id=resource_id,
        amount_minor=amount_minor,
        arguments=arguments,
    )


def _load_real_authorizer() -> CedarAuthorizer:
    policies = load_text_policies(POLICIES_DIR)
    schema = load_schema_text(SCHEMA_FILE)
    return CedarAuthorizer(policies=policies, schema=schema)


def test_cedar_allows_valid_request_from_plaintext_policies() -> None:
    authorizer = _load_real_authorizer()
    decision = authorizer.authorize(_make_request(amount_minor=25_000))

    assert decision.allowed is True
    assert decision.decision == "allow"
    assert decision.errors == ()
    assert decision.fail_closed_reason is None
    assert "permit_standard_tool" in decision.reasons


def test_cedar_forbid_overrides_permit_and_records_deny_reason() -> None:
    authorizer = _load_real_authorizer()

    # Matches permit_standard_tool (amount <= 100000) AND forbid_unlisted_recipient.
    unlisted = authorizer.authorize(_make_request(amount_minor=1_000, recipient_in_allowlist=False))
    assert unlisted.allowed is False
    assert unlisted.decision == "deny"
    assert unlisted.fail_closed_reason is None
    assert "forbid_unlisted_recipient" in unlisted.reasons

    # Matches permit_standard_tool (amount <= 100000) AND forbid_high_value_wire_transfer (> 50000).
    high_wire = authorizer.authorize(
        _make_request(tool_name="wire_transfer", amount_minor=75_000, recipient_in_allowlist=True)
    )
    assert high_wire.allowed is False
    assert high_wire.decision == "deny"
    assert "forbid_high_value_wire_transfer" in high_wire.reasons


def test_cedar_default_deny_when_no_permit_matches() -> None:
    authorizer = _load_real_authorizer()
    # Above permit threshold ($1,000.00 = 100_000 cents)
    decision = authorizer.authorize(_make_request(amount_minor=150_000))
    assert decision.allowed is False
    assert decision.decision == "deny"
    assert decision.fail_closed_reason is None


def test_cedar_fails_closed_on_schema_violation_and_invalid_schema() -> None:
    policies = load_text_policies(POLICIES_DIR)
    schema = load_schema_text(SCHEMA_FILE)
    authorizer = CedarAuthorizer(policies=policies, schema=schema)

    # Extra undeclared context attribute violates typed schema.
    bad_ctx_req = _make_request(extra_args={"undeclared_flag": True})
    decision = authorizer.authorize(bad_ctx_req)
    assert decision.allowed is False
    assert decision.decision == "deny"
    assert decision.fail_closed_reason is not None
    assert len(decision.errors) > 0

    # Invalid schema text fails closed without raising.
    bad_schema_authz = CedarAuthorizer(policies=policies, schema="{not valid schema json")
    schema_err = bad_schema_authz.authorize(_make_request())
    assert schema_err.allowed is False
    assert schema_err.decision == "deny"
    assert schema_err.fail_closed_reason is not None


def test_cedar_fails_closed_on_invalid_policy_syntax() -> None:
    schema = load_schema_text(SCHEMA_FILE)
    authorizer = CedarAuthorizer(policies="permit( broken syntax ;;;", schema=schema)
    decision = authorizer.authorize(_make_request())

    assert decision.allowed is False
    assert decision.decision == "deny"
    assert decision.fail_closed_reason is not None


def test_cedar_fails_closed_on_no_decision_and_errors_with_allow() -> None:
    policies = load_text_policies(POLICIES_DIR)
    schema = load_schema_text(SCHEMA_FILE)

    def _no_decision_eval(*_args: Any, **_kwargs: Any) -> Any:
        return SimpleNamespace(
            decision=cedarpy.Decision.NoDecision,
            allowed=False,
            diagnostics=SimpleNamespace(reasons=[], errors=[]),
        )

    no_dec = CedarAuthorizer(policies=policies, schema=schema, evaluator=_no_decision_eval)
    d1 = no_dec.authorize(_make_request())
    assert d1.allowed is False
    assert d1.decision == "deny"
    assert d1.fail_closed_reason == "cedar_no_decision"

    def _allow_with_errors_eval(*_args: Any, **_kwargs: Any) -> Any:
        return SimpleNamespace(
            decision=cedarpy.Decision.Allow,
            allowed=True,
            diagnostics=SimpleNamespace(reasons=["policy0"], errors=["unexpected diagnostic"]),
        )

    err_authz = CedarAuthorizer(policies=policies, schema=schema, evaluator=_allow_with_errors_eval)
    d2 = err_authz.authorize(_make_request())
    assert d2.allowed is False
    assert d2.decision == "deny"
    assert d2.fail_closed_reason == "cedar_diagnostics_errors"
    assert d2.errors == ("unexpected diagnostic",)


def test_cedar_fails_closed_when_evaluator_raises() -> None:
    policies = load_text_policies(POLICIES_DIR)
    schema = load_schema_text(SCHEMA_FILE)

    def _exploding_eval(*_args: Any, **_kwargs: Any) -> Any:
        msg = "rust engine panicked"
        raise RuntimeError(msg)

    authorizer = CedarAuthorizer(policies=policies, schema=schema, evaluator=_exploding_eval)
    decision = authorizer.authorize(_make_request())

    assert decision.allowed is False
    assert decision.decision == "deny"
    assert decision.fail_closed_reason is not None
    assert "RuntimeError" in decision.fail_closed_reason


def test_policy_and_schema_file_loaders_reject_missing_inputs(tmp_path: Path) -> None:
    empty_dir = tmp_path / "empty_policies"
    empty_dir.mkdir()
    with pytest.raises(FileNotFoundError):
        load_text_policies(empty_dir)
    with pytest.raises(FileNotFoundError):
        load_text_policies(tmp_path / "does_not_exist")
    with pytest.raises(FileNotFoundError):
        load_schema_text(tmp_path / "missing.cedarschema.json")


def test_approval_gate_independent_decisions() -> None:
    gate = ApprovalGate(
        always_require=frozenset({"wire_transfer"}),
        amount_threshold_minor=50_000,
    )

    # Low-value non-sensitive tool does not require approval.
    low_refund = _make_request(tool_name="refund", amount_minor=10_000)
    r_not_req = gate.evaluate(low_refund)
    assert r_not_req.needs_approval is False
    assert r_not_req.status == "not_required"

    # always_require tool requires approval regardless of amount.
    small_wire = _make_request(tool_name="wire_transfer", amount_minor=100)
    r_pending = gate.evaluate(small_wire, approved=False)
    assert r_pending.needs_approval is True
    assert r_pending.status == "pending_approval"

    r_approved = gate.evaluate(small_wire, approved=True)
    assert r_approved.needs_approval is True
    assert r_approved.status == "approved"

    # amount_minor >= amount_threshold_minor triggers approval even for other tools.
    boundary_refund = _make_request(tool_name="refund", amount_minor=50_000)
    r_boundary_pending = gate.evaluate(boundary_refund, approved=False)
    assert r_boundary_pending.needs_approval is True
    assert r_boundary_pending.status == "pending_approval"

    r_boundary_approved = gate.evaluate(boundary_refund, approved=True)
    assert r_boundary_approved.needs_approval is True
    assert r_boundary_approved.status == "approved"

    # Gate without amount threshold only checks always_require.
    no_thresh_gate = ApprovalGate(always_require=frozenset({"delete_account"}))
    assert no_thresh_gate.evaluate(boundary_refund).status == "not_required"
    assert (
        no_thresh_gate.evaluate(_make_request(tool_name="delete_account")).status
        == "pending_approval"
    )
