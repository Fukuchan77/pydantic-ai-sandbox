"""Shared test support primitives for the harness verification lane."""

from __future__ import annotations

__all__ = ["NetworkReachError"]


class NetworkReachError(RuntimeError):
    """Raised when a hermetic unit test attempts to reach the network (NFR-2)."""
