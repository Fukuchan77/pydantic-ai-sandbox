"""Sliding-window cumulative guard with injected clock and atomic check-and-record (H-2)."""

from __future__ import annotations

import asyncio
import threading
from collections import deque
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from patterns_harness.domain import CumulativeDecision

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from patterns_harness.domain import Clock, CumulativePolicy


def _validate_amount_minor(amount_minor: object) -> int:
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int) or amount_minor < 0:
        msg = "amount_minor must be a non-negative integer (bool and float are forbidden)"
        raise ValueError(msg)
    return amount_minor


def _read_aware_clock(clock: Clock) -> datetime:
    current = clock()
    if current.tzinfo is None or current.utcoffset() is None:
        msg = "injected clock must return a timezone-aware datetime"
        raise ValueError(msg)
    return current


class CumulativeGuard:
    """Enforces per-(user_id, tool_name) sliding-window sum and count ceilings atomically."""

    def __init__(
        self,
        policies: Mapping[str, CumulativePolicy],
        *,
        now: Clock,
        before_record_hook: Callable[[], None] | None = None,
    ) -> None:
        self._policies = dict(policies)
        self._now = now
        self._before_record_hook = before_record_hook
        self._lock = threading.Lock()
        self._async_lock = asyncio.Lock()
        self._history: dict[tuple[str, str], deque[tuple[datetime, int]]] = {}

    def _prune_and_check(
        self,
        key: tuple[str, str],
        policy: CumulativePolicy,
        current: datetime,
        amount_minor: int,
    ) -> tuple[bool, int, int, str | None]:
        entries = self._history.setdefault(key, deque())
        cutoff = current - timedelta(seconds=policy.window_seconds)
        while entries and entries[0][0] <= cutoff:
            entries.popleft()

        window_sum = sum(entry_amount for _, entry_amount in entries)
        window_count = len(entries)

        if policy.max_count is not None and window_count + 1 > policy.max_count:
            return False, window_sum, window_count, "count_limit_exceeded"
        if policy.max_sum_minor is not None and window_sum + amount_minor > policy.max_sum_minor:
            return False, window_sum, window_count, "sum_limit_exceeded"
        return True, window_sum, window_count, None

    def check_and_record(
        self,
        user_id: str,
        tool_name: str,
        amount_minor: int,
    ) -> CumulativeDecision:
        """Atomically check cumulative limits and record the call when permitted."""
        _validate_amount_minor(amount_minor)
        current = _read_aware_clock(self._now)
        policy = self._policies.get(tool_name)
        if policy is None:
            return CumulativeDecision(allowed=True, window_sum_minor=0, window_count=0)

        key = (user_id, tool_name)
        with self._lock:
            allowed, window_sum, window_count, reason = self._prune_and_check(
                key, policy, current, amount_minor
            )
            if not allowed:
                return CumulativeDecision(
                    allowed=False,
                    window_sum_minor=window_sum,
                    window_count=window_count,
                    reason=reason,
                )
            if self._before_record_hook is not None:
                self._before_record_hook()
            self._history[key].append((current, amount_minor))
            return CumulativeDecision(
                allowed=True,
                window_sum_minor=window_sum + amount_minor,
                window_count=window_count + 1,
            )

    async def check_and_record_async(
        self,
        user_id: str,
        tool_name: str,
        amount_minor: int,
    ) -> CumulativeDecision:
        """Asynchronously check and record cumulative limits with coroutine-level atomicity."""
        _validate_amount_minor(amount_minor)
        current = _read_aware_clock(self._now)
        policy = self._policies.get(tool_name)
        if policy is None:
            return CumulativeDecision(allowed=True, window_sum_minor=0, window_count=0)

        key = (user_id, tool_name)
        async with self._async_lock:
            with self._lock:
                allowed, window_sum, window_count, reason = self._prune_and_check(
                    key, policy, current, amount_minor
                )
            if not allowed:
                return CumulativeDecision(
                    allowed=False,
                    window_sum_minor=window_sum,
                    window_count=window_count,
                    reason=reason,
                )
            await asyncio.sleep(0)
            with self._lock:
                self._history[key].append((current, amount_minor))
            return CumulativeDecision(
                allowed=True,
                window_sum_minor=window_sum + amount_minor,
                window_count=window_count + 1,
            )
