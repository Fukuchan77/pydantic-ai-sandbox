"""Requester/approver separation, input bounds, and store bounds (spec 013 R10-R13).

Covers the 2026-12-10 security-review findings for the HITL lane:

* ``/resume`` needs an authenticated approver who is not the ``/run``
  requester (``403``), and a refused self-approval must not consume the
  session (the real approver can still decide);
* ``prompt`` and ``Decision.message`` are length-bounded;
* ``SessionStore`` expires and caps records and deletes consumed ones;
* ``deps_factory`` reaches the agent and the sticky taint flag survives the
  stop/resume boundary.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import RunUsage, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from patterns_hitl.agent import HitlDeps, build_agent
from patterns_hitl.app import MAX_DECISION_MESSAGE_CHARS, create_app
from patterns_hitl.settings import HitlSettings
from patterns_hitl.store import SessionCapacityError, SessionStore, UnknownSessionError
from tests.support.auth import header_authenticator
from tests.support.function_model_scripts import (
    apply_discount_call,
    call_counting_script,
    final_result_call,
)
from tests.support.in_memory_audit import InMemoryAuditEmitter

if TYPE_CHECKING:
    from fastapi import FastAPI

_ALICE = {"X-Subject": "alice"}
_ALICE_APPROVER = {"X-Subject": "alice", "X-Roles": "approver"}
_BOB = {"X-Subject": "bob", "X-Roles": "approver"}
_CAROL_NOT_APPROVER = {"X-Subject": "carol"}


def _app(*phases: ToolCallPart, **kwargs: object) -> FastAPI:
    agent = build_agent(FunctionModel(call_counting_script(*phases)))
    return create_app(
        agent=agent,
        authenticate=header_authenticator,
        deps_factory=kwargs.pop("deps_factory", HitlDeps),  # pyright: ignore[reportArgumentType]
        store=kwargs.pop("store", SessionStore()),  # pyright: ignore[reportArgumentType]
        instrument=False,
        **kwargs,  # pyright: ignore[reportArgumentType]
    )


def _pending(client: TestClient, headers: dict[str, str] = _ALICE) -> dict[str, object]:
    response = client.post("/run", json={"prompt": "Apply a $100 discount."}, headers=headers)
    assert response.status_code == 200
    return response.json()


def _approve_body(pending: dict[str, object]) -> dict[str, object]:
    call_id = pending["approvals"][0]["tool_call_id"]  # type: ignore[index]
    return {"session_id": pending["session_id"], "decisions": {call_id: {"approved": True}}}


def test_run_and_resume_reject_unauthenticated_callers() -> None:
    with TestClient(_app(final_result_call())) as client:
        assert client.post("/run", json={"prompt": "x"}).status_code == 401
        resume = client.post(
            "/resume", json={"session_id": "s", "decisions": {"c": {"approved": True}}}
        )
        assert resume.status_code == 401


def test_requester_cannot_approve_their_own_run_even_with_approver_role() -> None:
    app = _app(apply_discount_call(amount_usd=100.0), final_result_call())
    with TestClient(app) as client:
        pending = _pending(client, _ALICE_APPROVER)
        response = client.post("/resume", json=_approve_body(pending), headers=_ALICE_APPROVER)

    assert response.status_code == 403
    assert response.json() == {"detail": "requester cannot approve their own run"}


def test_refused_self_approval_does_not_consume_the_session() -> None:
    app = _app(apply_discount_call(amount_usd=100.0), final_result_call())
    with TestClient(app) as client:
        pending = _pending(client, _ALICE_APPROVER)
        refused = client.post("/resume", json=_approve_body(pending), headers=_ALICE_APPROVER)
        approved = client.post("/resume", json=_approve_body(pending), headers=_BOB)

    assert refused.status_code == 403
    assert approved.status_code == 200
    assert approved.json()["status"] == "completed"


def test_non_approver_is_refused_before_the_session_is_claimed() -> None:
    app = _app(apply_discount_call(amount_usd=100.0), final_result_call())
    with TestClient(app) as client:
        pending = _pending(client)
        refused = client.post("/resume", json=_approve_body(pending), headers=_CAROL_NOT_APPROVER)
        approved = client.post("/resume", json=_approve_body(pending), headers=_BOB)

    assert refused.status_code == 403
    assert refused.json() == {"detail": "approver role required"}
    assert approved.status_code == 200


def test_non_approver_gets_403_for_unknown_session_so_existence_is_not_probeable() -> None:
    with TestClient(_app(final_result_call())) as client:
        response = client.post(
            "/resume",
            json={"session_id": "nope", "decisions": {"c": {"approved": True}}},
            headers=_CAROL_NOT_APPROVER,
        )

    assert response.status_code == 403


def test_audit_event_records_approver_and_requester() -> None:
    emitter = InMemoryAuditEmitter()
    app = _app(apply_discount_call(amount_usd=100.0), final_result_call(), audit_emitter=emitter)
    with TestClient(app) as client:
        pending = _pending(client)
        client.post("/resume", json=_approve_body(pending), headers=_BOB)

    (event,) = emitter.events
    assert (event.approver, event.requester) == ("bob", "alice")


def test_run_rejects_prompt_over_the_configured_limit() -> None:
    app = _app(final_result_call(), settings=HitlSettings(max_prompt_chars=10))
    with TestClient(app) as client:
        too_long = client.post("/run", json={"prompt": "x" * 11}, headers=_ALICE)
        at_limit = client.post("/run", json={"prompt": "x" * 10}, headers=_ALICE)
        empty = client.post("/run", json={"prompt": ""}, headers=_ALICE)

    assert too_long.status_code == 422
    assert at_limit.status_code == 200
    assert empty.status_code == 422


def test_default_prompt_limit_matches_the_root_app() -> None:
    assert HitlSettings().max_prompt_chars == 8192


def test_decision_message_over_limit_is_rejected() -> None:
    app = _app(apply_discount_call(amount_usd=100.0), final_result_call())
    with TestClient(app) as client:
        pending = _pending(client)
        call_id = pending["approvals"][0]["tool_call_id"]  # type: ignore[index]
        payload: dict[str, Any] = {
            "session_id": pending["session_id"],
            "decisions": {
                call_id: {"approved": False, "message": "x" * (MAX_DECISION_MESSAGE_CHARS + 1)}
            },
        }
        response = client.post("/resume", json=payload, headers=_BOB)

    assert response.status_code == 422


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_store_expires_records_after_ttl() -> None:
    clock = _Clock()
    store = SessionStore(ttl_seconds=10, clock=clock)
    session_id = store.create([], RunUsage(), frozenset({"c"}), requester="alice")

    clock.now = 9.0
    assert store.claim(session_id).requester == "alice"
    store.release(session_id)
    clock.now = 20.0  # release refreshed the record at t=9; 11s later it expires
    with pytest.raises(UnknownSessionError):
        store.claim(session_id)
    assert len(store) == 0


def test_store_evicts_the_oldest_record_at_capacity() -> None:
    clock = _Clock()
    store = SessionStore(max_sessions=2, clock=clock)
    first = store.create([], RunUsage())
    clock.now = 1.0
    second = store.create([], RunUsage())
    clock.now = 2.0
    third = store.create([], RunUsage())

    assert len(store) == 2
    with pytest.raises(UnknownSessionError):
        store.claim(first)
    assert store.claim(second)
    assert store.claim(third)


def test_in_flight_session_is_not_evicted_by_new_runs() -> None:
    """Review 2026-12-10 follow-up: a claimed session survives /run floods and stays approvable."""
    clock = _Clock()
    store = SessionStore(max_sessions=2, clock=clock)
    claimed = store.create([], RunUsage(), frozenset({"c"}), requester="alice")
    store.claim(claimed)
    clock.now = 1.0
    store.create([], RunUsage())
    clock.now = 2.0
    store.create([], RunUsage())  # evicts the pending one, never the in_flight one

    assert len(store) == 2
    store.settle_pending(
        claimed,
        history=[],
        usage=RunUsage(),
        pending_call_ids=frozenset({"c2"}),
        requester="alice",
    )
    assert len(store) == 2
    assert store.claim(claimed).requester == "alice"


def test_store_full_of_in_flight_sessions_refuses_new_ones() -> None:
    store = SessionStore(max_sessions=1)
    store.claim(store.create([], RunUsage()))

    with pytest.raises(SessionCapacityError):
        store.create([], RunUsage())


def test_settle_pending_readmits_an_expired_record_with_its_requester() -> None:
    clock = _Clock()
    store = SessionStore(max_sessions=1, ttl_seconds=10, clock=clock)
    session_id = store.create([], RunUsage(), frozenset({"c"}), requester="alice")
    store.claim(session_id)
    clock.now = 11.0  # the resume outlived the TTL
    other = store.create([], RunUsage())  # store is full again (pending record)

    store.settle_pending(
        session_id,
        history=[],
        usage=RunUsage(),
        pending_call_ids=frozenset({"c2"}),
        requester="alice",
    )

    assert len(store) == 1
    assert store.get(session_id).requester == "alice"
    with pytest.raises(KeyError):
        store.get(other)


def test_run_returns_503_when_every_session_is_in_flight() -> None:
    store = SessionStore(max_sessions=1)
    store.claim(store.create([], RunUsage()))
    app = _app(apply_discount_call(amount_usd=100.0), final_result_call(), store=store)
    with TestClient(app) as client:
        response = client.post("/run", json={"prompt": "x"}, headers=_ALICE)

    assert response.status_code == 503


def test_consume_deletes_the_record_and_is_idempotent() -> None:
    store = SessionStore()
    session_id = store.create([], RunUsage())
    store.consume(session_id)
    store.consume(session_id)

    assert len(store) == 0
    with pytest.raises(KeyError):
        store.get(session_id)


def test_completed_runs_do_not_accumulate_in_the_store() -> None:
    store = SessionStore()
    app = _app(final_result_call(), store=store)
    with TestClient(app) as client:
        for _ in range(5):
            assert client.post("/run", json={"prompt": "x"}, headers=_ALICE).status_code == 200

    assert len(store) == 0


def test_store_rejects_non_positive_bounds() -> None:
    with pytest.raises(ValueError, match="positive"):
        SessionStore(max_sessions=0)


def _search_call() -> ToolCallPart:
    return ToolCallPart("search_customer_context", {"customer_id": "cust-1"})


def test_deps_factory_wires_the_recipient_allowlist_and_taint_survives_resume() -> None:
    """A populated directory taints the run; the flag is restored after the stop/resume boundary."""
    seen: list[HitlDeps] = []

    def factory() -> HitlDeps:
        deps = HitlDeps(customer_directory={"cust-1": "VIP, disputes often"})
        seen.append(deps)
        return deps

    # Amount below the risk threshold would normally skip approval; the taint
    # forces approval, then a second below-threshold call after resume must
    # still be gated because the flag was restored.
    app = _app(
        _search_call(),
        apply_discount_call(target_id="cust-1", amount_usd=5.0),
        apply_discount_call(target_id="cust-1", amount_usd=5.0),
        final_result_call(),
        deps_factory=factory,
    )
    with TestClient(app) as client:
        first = _pending(client)
        second = client.post("/resume", json=_approve_body(first), headers=_BOB)

    assert first["status"] == "pending_approval"
    assert second.json()["status"] == "pending_approval"  # still gated after resume
    assert len(seen) == 2
    assert seen[0].tainted is True
    assert seen[1].tainted is True
