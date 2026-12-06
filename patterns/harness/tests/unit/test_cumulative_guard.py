"""H-2 unit tests: CumulativeGuard split-to-evade, clock injection, AST check, and atomicity."""

from __future__ import annotations

import ast
import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from patterns_harness.domain import CumulativePolicy
from patterns_harness.guards.cumulative import CumulativeGuard
from tests.support.fakes import FakeClock

CUMULATIVE_MODULE = (
    Path(__file__).resolve().parents[2] / "src" / "patterns_harness" / "guards" / "cumulative.py"
)


def test_split_to_evade_blocked_by_cumulative_sum_and_recovers_after_window() -> None:
    clock = FakeClock(datetime(2026, 12, 6, 10, 0, 0, tzinfo=UTC))
    guard = CumulativeGuard(
        {"refund": CumulativePolicy(window_seconds=60.0, max_sum_minor=10_000)},
        now=clock,
    )

    # Three calls each below a $50 per-call cap, summing to $90 -> allowed.
    d1 = guard.check_and_record("alice", "refund", 3_000)
    d2 = guard.check_and_record("alice", "refund", 3_000)
    d3 = guard.check_and_record("alice", "refund", 3_000)
    assert (d1.allowed, d2.allowed, d3.allowed) == (True, True, True)
    assert d3.window_sum_minor == 9_000
    assert d3.window_count == 3

    # Fourth call ($20) pushes cumulative sum to $110 > $100 -> rejected and NOT recorded.
    d4 = guard.check_and_record("alice", "refund", 2_000)
    assert d4.allowed is False
    assert d4.reason == "sum_limit_exceeded"
    assert d4.window_sum_minor == 9_000
    assert d4.window_count == 3

    # A $10 call still fits in the remaining $10 budget (proving d4 was not recorded).
    d5 = guard.check_and_record("alice", "refund", 1_000)
    assert d5.allowed is True
    assert d5.window_sum_minor == 10_000
    assert d5.window_count == 4

    # Different user and different tool are isolated.
    other_user = guard.check_and_record("bob", "refund", 9_000)
    assert other_user.allowed is True
    unconfigured_tool = guard.check_and_record("alice", "search_kb", 99_999)
    assert unconfigured_tool.allowed is True

    # Advancing past the 60s window prunes old entries and allows new calls.
    clock.advance(61.0)
    d_after = guard.check_and_record("alice", "refund", 8_000)
    assert d_after.allowed is True
    assert d_after.window_sum_minor == 8_000
    assert d_after.window_count == 1


def test_split_to_evade_blocked_by_cumulative_count() -> None:
    clock = FakeClock()
    guard = CumulativeGuard(
        {"refund": CumulativePolicy(window_seconds=60.0, max_count=2)},
        now=clock,
    )

    assert guard.check_and_record("alice", "refund", 100).allowed is True
    assert guard.check_and_record("alice", "refund", 100).allowed is True

    d3 = guard.check_and_record("alice", "refund", 100)
    assert d3.allowed is False
    assert d3.reason == "count_limit_exceeded"
    assert d3.window_count == 2
    assert d3.window_sum_minor == 200

    clock.advance(60.0)
    assert guard.check_and_record("alice", "refund", 100).allowed is True


def test_requires_injected_now_and_rejects_naive_clock_and_bad_amounts() -> None:
    bad_init: Any = CumulativeGuard
    with pytest.raises(TypeError):
        bad_init({"refund": CumulativePolicy(window_seconds=60.0, max_count=1)})

    naive_guard = CumulativeGuard(
        {"refund": CumulativePolicy(window_seconds=60.0, max_count=1)},
        now=lambda: datetime(2026, 12, 6, 10, 0, 0),
    )
    with pytest.raises(ValueError, match="timezone-aware"):
        naive_guard.check_and_record("alice", "refund", 100)

    clock = FakeClock()
    guard = CumulativeGuard(
        {"refund": CumulativePolicy(window_seconds=60.0, max_sum_minor=1_000, max_count=2)},
        now=clock,
    )
    for bad_amount in (-1, True, False, 1.5):
        with pytest.raises(ValueError, match="amount_minor"):
            guard.check_and_record("alice", "refund", bad_amount)  # type: ignore[arg-type]

    # None of the invalid inputs mutated history.
    ok = guard.check_and_record("alice", "refund", 1_000)
    assert ok.allowed is True
    assert ok.window_count == 1
    assert ok.window_sum_minor == 1_000


def test_cumulative_module_ast_never_references_system_clock() -> None:
    source = CUMULATIVE_MODULE.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(CUMULATIVE_MODULE))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "time", "guards/cumulative.py must not import time"
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "time", "guards/cumulative.py must not import from time"
        elif isinstance(node, ast.Attribute):
            assert node.attr not in {"now", "utcnow"}, (
                f"guards/cumulative.py must not reference datetime.{node.attr}"
            )


def test_multithreaded_concurrent_calls_cannot_double_pass_boundary() -> None:
    clock = FakeClock()
    workers = 8
    barrier = threading.Barrier(workers)

    def _slow_hook() -> None:
        # Keeps the check->record gap wide so an unlocked implementation races deterministically.
        time.sleep(0.01)

    guard = CumulativeGuard(
        {"refund": CumulativePolicy(window_seconds=60.0, max_sum_minor=1_000)},
        now=clock,
        before_record_hook=_slow_hook,
    )

    def _invoke(_idx: int) -> bool:
        barrier.wait()
        return guard.check_and_record("alice", "refund", 600).allowed

    with ThreadPoolExecutor(max_workers=workers) as pool:
        outcomes = list(pool.map(_invoke, range(workers)))

    assert outcomes.count(True) == 1
    assert outcomes.count(False) == workers - 1


async def test_async_concurrent_calls_cannot_double_pass_boundary() -> None:
    clock = FakeClock()
    guard = CumulativeGuard(
        {"refund": CumulativePolicy(window_seconds=60.0, max_sum_minor=1_000)},
        now=clock,
        before_record_hook=lambda: time.sleep(0.01),
    )

    decisions = await asyncio.gather(
        *(guard.check_and_record_async("alice", "refund", 600) for _ in range(8))
    )
    allowed = [d for d in decisions if d.allowed]
    denied = [d for d in decisions if not d.allowed]

    assert len(allowed) == 1
    assert len(denied) == 7
    assert all(d.reason == "sum_limit_exceeded" for d in denied)
    unconfigured = await guard.check_and_record_async("alice", "search_kb", 100)
    assert unconfigured.allowed is True


async def test_mixed_sync_and_async_concurrent_calls_cannot_double_pass_boundary() -> None:
    clock = FakeClock()
    guard = CumulativeGuard(
        {"refund": CumulativePolicy(window_seconds=60.0, max_sum_minor=1_000)},
        now=clock,
        before_record_hook=lambda: time.sleep(0.01),
    )

    async def _sync_caller() -> Any:
        return guard.check_and_record("alice", "refund", 600)

    async def _thread_sync_caller() -> Any:
        return await asyncio.to_thread(guard.check_and_record, "alice", "refund", 600)

    decisions = await asyncio.gather(
        guard.check_and_record_async("alice", "refund", 600),
        _sync_caller(),
        _thread_sync_caller(),
        guard.check_and_record_async("alice", "refund", 600),
    )
    allowed = [d for d in decisions if d.allowed]
    denied = [d for d in decisions if not d.allowed]

    assert len(allowed) == 1
    assert len(denied) == 3
    assert all(d.reason == "sum_limit_exceeded" for d in denied)
