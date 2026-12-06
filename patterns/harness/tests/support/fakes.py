"""Deterministic test fakes for the harness unit suite."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta


class FakeClock:
    """Deterministic injectable clock for unit tests (R2.2)."""

    def __init__(self, initial: datetime | None = None) -> None:
        self._now = initial if initial is not None else datetime(2026, 12, 6, 0, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        """Return the current fake timestamp."""
        return self._now

    def advance(self, delta: float | timedelta) -> datetime:
        """Advance the clock by ``delta`` seconds or a ``timedelta`` and return the new time."""
        step = delta if isinstance(delta, timedelta) else timedelta(seconds=delta)
        self._now = self._now + step
        return self._now
