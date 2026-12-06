"""Hermetic-guard fixture for the harness unit suite (NFR-2).

Every unit test runs deterministically without network access. The autouse
``block_network`` fixture turns any accidental internet socket connect or DNS
lookup into a loud ``NetworkReachError``. Local ``AF_UNIX`` sockets (such as
asyncio's self-pipe) delegate to the genuine implementation. Live PostgreSQL
tests live under ``tests/integration`` outside this fixture's scope.
"""

from __future__ import annotations

import socket
from typing import TYPE_CHECKING

import pytest

from tests.support import NetworkReachError

if TYPE_CHECKING:
    from collections.abc import Callable

_INET_FAMILIES = frozenset({socket.AF_INET, socket.AF_INET6})
_Address = tuple[object, ...] | str | bytes


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Loud-fail on any internet socket connect or DNS resolution."""

    def _make_guard(real: Callable[[socket.socket, _Address], object]) -> Callable[..., object]:
        def _guard(self: socket.socket, address: _Address) -> object:
            if self.family in _INET_FAMILIES:
                msg = f"hermetic unit lane reached the network: {address!r}"
                raise NetworkReachError(msg)
            return real(self, address)

        return _guard

    def _guarded_getaddrinfo(*args: object, **kwargs: object) -> object:
        msg = f"hermetic unit lane attempted DNS resolution: {args!r}"
        raise NetworkReachError(msg)

    monkeypatch.setattr(socket.socket, "connect", _make_guard(socket.socket.connect))
    monkeypatch.setattr(socket.socket, "connect_ex", _make_guard(socket.socket.connect_ex))
    monkeypatch.setattr(socket, "getaddrinfo", _guarded_getaddrinfo)
