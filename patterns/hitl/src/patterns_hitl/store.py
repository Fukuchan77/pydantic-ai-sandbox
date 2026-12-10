"""In-memory session store for the HITL stop/approve/resume harness (Task 5.2).

Holds the state a stop/resume boundary needs to survive an HTTP round-trip:
the accumulated ``message_history`` and ``usage`` for a session, keyed by a
server-generated id, plus (spec 013 R1/R2) the consumption state machine
that makes a session claimable exactly once per pending round and
permanently unresumable once terminated. Persistence remains out of scope for
this MVP lane (plan.md SessionStore); memory is bounded by a TTL and a
max-entries cap (security review 2026-12-10, finding "SessionStore unbounded").
"""

from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

if TYPE_CHECKING:
    from collections.abc import Callable

    from pydantic_ai import ModelMessage, RunUsage

DEFAULT_MAX_SESSIONS = 1000
DEFAULT_SESSION_TTL_SECONDS = 900.0

__all__ = [
    "SessionCapacityError",
    "SessionRecord",
    "SessionStore",
    "UnknownSessionError",
    "new_session_id",
]

SessionState = Literal["pending", "in_flight", "consumed"]


def new_session_id() -> str:
    """Generate a fresh session id (spec 013 R1.1).

    The single point of id generation, backed by ``uuid.uuid4()`` (CPython's
    ``os.urandom``-seeded CSPRNG) -- centralized so it is the one place
    audited for randomness, rather than inlined at each call site (research.md AD-1).

    Returns:
        A random UUID4 string, unrelated to any other id this process has
        generated (R1.3).
    """
    return str(uuid4())


class UnknownSessionError(Exception):
    """A session id could not be claimed: unknown, in_flight, or consumed.

    Deliberately carries no detail distinguishing which of those three
    cases occurred (existence secrecy, spec 013 R1.2) -- the HTTP boundary
    maps this to a single fixed 404 body regardless of cause.
    """


class SessionCapacityError(Exception):
    """The store is full and every live record is ``in_flight``, so none can be evicted.

    ``in_flight`` records are never evicted for capacity: a resume is running
    against them and evicting one would strand its approval. The HTTP
    boundary maps this to ``503``.
    """


@dataclass(frozen=True)
class SessionRecord:
    """A stopped or resumed run's carried-over state.

    Attributes:
        history: The full message history up to the last stop/resume point,
            fed back into the next ``agent.run(message_history=...)`` call.
        usage: The usage accumulated so far, fed back via
            ``agent.run(usage=...)`` so budgets are enforced across the
            stop/resume boundary rather than per-request (plan.md AD-4).
        state: Where this session sits in the consumption state machine
            (spec 013 R2, research.md AD-2): ``pending`` -- awaiting a
            claim; ``in_flight`` -- claimed, a resume is running against it;
            ``consumed`` -- terminated, never claimable again.
        pending_call_ids: The ``tool_call_id`` set a caller's decisions must
            be a subset of to resume this session (R2.3). Replaced wholesale
            on each re-defer by :meth:`SessionStore.settle_pending`, so a
            stale id from a prior round is never valid (R2.2).
        requester: The authenticated subject that started the run via
            ``/run``. ``/resume`` refuses an approver equal to this subject
            (requester/approver separation, spec 013 R10). ``None`` means
            "unknown" and is treated as unapprovable by the HTTP boundary
            (fail closed).
        tainted: The sticky X-9b taint flag at the stop point, restored into
            the resumed run's deps so it survives the stop/resume boundary.
        updated_at: Store-clock timestamp of the last write, used for TTL and
            oldest-first eviction. Excluded from equality.
    """

    history: list[ModelMessage]
    usage: RunUsage
    state: SessionState = "pending"
    pending_call_ids: frozenset[str] = frozenset()
    requester: str | None = None
    tainted: bool = False
    updated_at: float = field(default=0.0, compare=False)


class SessionStore:
    """In-memory, process-local session state (plan.md SessionStore, R8.4).

    Bounded: every record expires ``ttl_seconds`` after its last write, and
    when ``max_sessions`` is reached the least-recently-written record that
    is not ``in_flight`` is evicted to admit a new one (spec 013 R11). Consumed sessions are deleted,
    not retained -- a deleted id is indistinguishable from an unknown one, so
    existence secrecy (R1.2) is unchanged. Under a flood, eviction can drop
    a legitimate pending session; rate-limit ``/run`` upstream
    (``patterns/rate-limit``). Not durable and not shared across processes. A Durable Execution backend (Temporal /
    DBOS / Prefect, per the README's Durable Execution note) is the natural
    production replacement for this class, not an extension of it.
    """

    def __init__(
        self,
        *,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
        ttl_seconds: float = DEFAULT_SESSION_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Build an empty store.

        Args:
            max_sessions: Maximum live records; the oldest is evicted past it.
            ttl_seconds: Lifetime of a record since its last write.
            clock: Monotonic time source; injectable for deterministic tests.

        Raises:
            ValueError: If ``max_sessions`` or ``ttl_seconds`` is not positive.
        """
        if max_sessions < 1 or ttl_seconds <= 0:
            msg = "max_sessions and ttl_seconds must be positive"
            raise ValueError(msg)
        self._max_sessions = max_sessions
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        # Ordered oldest-write-first: every write goes through ``_put``.
        self._records: OrderedDict[str, SessionRecord] = OrderedDict()

    def __len__(self) -> int:
        """Return the number of live (unexpired) records."""
        self._purge_expired()
        return len(self._records)

    def _put(self, session_id: str, record: SessionRecord) -> None:
        self._records[session_id] = replace(record, updated_at=self._clock())
        self._records.move_to_end(session_id)

    def _make_room(self) -> None:
        """Evict the oldest non-``in_flight`` records until one more fits.

        Raises:
            SessionCapacityError: If the store is full of ``in_flight`` records.
        """
        self._purge_expired()
        while len(self._records) >= self._max_sessions:
            victim = next(
                (sid for sid, rec in self._records.items() if rec.state != "in_flight"), None
            )
            if victim is None:
                raise SessionCapacityError
            del self._records[victim]

    def _purge_expired(self) -> None:
        cutoff = self._clock() - self._ttl_seconds
        while self._records:
            oldest_id, oldest = next(iter(self._records.items()))
            if oldest.updated_at > cutoff:
                break
            del self._records[oldest_id]

    def create(
        self,
        history: list[ModelMessage],
        usage: RunUsage,
        pending_call_ids: frozenset[str] = frozenset(),
        *,
        requester: str | None = None,
        tainted: bool = False,
    ) -> str:
        """Persist a new, ``pending`` session's state and return its generated id.

        Args:
            history: The message history to store.
            usage: The usage accumulated so far.
            pending_call_ids: The tool call ids a caller may resolve when
                resuming this session (empty for a session with no pending
                approvals yet).
            requester: The authenticated subject that started the run.
            tainted: The run's sticky taint flag at this stop point.

        Returns:
            A freshly generated session id (R1.1, R1.3).

        Raises:
            SessionCapacityError: If the store is full of ``in_flight`` records.
        """
        self._make_room()
        session_id = new_session_id()
        self._put(
            session_id,
            SessionRecord(
                history=history,
                usage=usage,
                pending_call_ids=pending_call_ids,
                requester=requester,
                tainted=tainted,
            ),
        )
        return session_id

    def get(self, session_id: str) -> SessionRecord:
        """Look up a session's stored state without transitioning it.

        Args:
            session_id: The id returned by a prior :meth:`create` call.

        Returns:
            The session's current record.

        Raises:
            KeyError: If ``session_id`` is unknown, expired, or consumed.
                Callers at the HTTP boundary (``app.py``) map this to a 404 (R8.5).
        """
        self._purge_expired()
        return self._records[session_id]

    def claim(self, session_id: str) -> SessionRecord:
        """Claim a ``pending`` session, synchronously moving it to ``in_flight``.

        The transition happens before returning, with no ``await`` in
        between -- the caller (the HTTP boundary, Task 2) does not need any
        additional locking to make a second concurrent claim on the same
        session lose (research.md AD-2, plan.md H-1).

        Args:
            session_id: The id to claim.

        Returns:
            The now-``in_flight`` record.

        Raises:
            UnknownSessionError: If ``session_id`` is unknown, already
                ``in_flight``, or ``consumed`` -- all three raise the same
                exception with no distinguishing detail (R1.2, R2.1).
        """
        self._purge_expired()
        record = self._records.get(session_id)
        if record is None or record.state != "pending":
            raise UnknownSessionError
        self._put(session_id, replace(record, state="in_flight"))
        return self._records[session_id]

    def settle_pending(  # keyword-only record fields
        self,
        session_id: str,
        *,
        history: list[ModelMessage],
        usage: RunUsage,
        pending_call_ids: frozenset[str],
        requester: str | None,
        tainted: bool = False,
    ) -> None:
        """Return an ``in_flight`` session to ``pending`` after a re-defer.

        Replaces the stored history, usage, and ``pending_call_ids``
        wholesale -- the previous round's tool call ids are no longer part
        of the pending set once this returns (R2.2).

        ``requester`` is passed in explicitly (the harness read it from the
        record it resumed) rather than read back from the store: if the
        record expired while the resume ran, it is re-admitted under the same
        id with the original requester instead of being recreated as an
        unapprovable ``requester=None`` record, and re-admission goes through
        the same capacity check as :meth:`create`.

        Args:
            session_id: The session to settle.
            history: The message history up to the new stop point.
            usage: The usage accumulated so far.
            pending_call_ids: The new round's pending tool call ids.
            requester: The subject that started the run.
            tainted: The run's sticky taint flag at the new stop point.

        Raises:
            SessionCapacityError: If the record had to be re-admitted and the
                store is full of ``in_flight`` records.
        """
        if session_id not in self._records:
            self._make_room()
        self._put(
            session_id,
            SessionRecord(
                history=history,
                usage=usage,
                state="pending",
                pending_call_ids=pending_call_ids,
                requester=requester,
                tainted=tainted,
            ),
        )

    def consume(self, session_id: str) -> None:
        """Permanently terminate a session by deleting it; no further claim succeeds.

        Idempotent: consuming an id that already expired or was evicted is a
        no-op, so a slow resume never turns into a ``KeyError``.

        Args:
            session_id: The session to terminate.
        """
        self._records.pop(session_id, None)

    def release(self, session_id: str) -> None:
        """Return an ``in_flight`` session to ``pending`` without altering its pending set.

        Used on the 409 (pending-set-violation) path: no tool has run, so
        the session must stay resumable exactly as it was before the claim
        (R2.3).

        If the record expired meanwhile this is a no-op.

        Args:
            session_id: The session to release.
        """
        record = self._records.get(session_id)
        if record is not None:
            self._put(session_id, replace(record, state="pending"))
