"""Lane-wide test config: block real model requests and network reach (X-2).

Two layers of hermetic guard, kept for defense in depth:

* ``pydantic_ai.models.ALLOW_MODEL_REQUESTS = False`` stops the pydantic-ai model-calling path specifically.
* the autouse ``block_network`` fixture below stops *any* internet socket
  connect or DNS lookup -- an un-faked HTTP client, an OTLP export, or any
  other library reaching the network directly, not only a pydantic-ai model
  call. Targets internet *reach* (AF_INET/AF_INET6 connect + DNS), delegating
  AF_UNIX and other local sockets (asyncio's self-pipe, the API's own
  ``TestClient`` transport) to the genuine implementation so the app keeps
  working. ``test_smoke.py`` proves the guard is not vacuous.

Both are unit-suite-only: the integration suite lives in a separate
``tests/integration`` directory this conftest does not cover, and flips
``ALLOW_MODEL_REQUESTS`` back on explicitly under its
``RUN_INTEGRATION_PATTERNS`` gate.
"""

from __future__ import annotations

import os
import socket
from typing import TYPE_CHECKING

import pytest
from pydantic_ai import models

from tests.support.hermetic import NetworkReachError

if TYPE_CHECKING:
    from collections.abc import Callable

if os.environ.get("RUN_INTEGRATION_PATTERNS") != "1":
    models.ALLOW_MODEL_REQUESTS = False

_INET_FAMILIES = frozenset({socket.AF_INET, socket.AF_INET6})
_Address = tuple[object, ...] | str | bytes


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Loud-fail on any internet socket connect or DNS lookup (hermetic guard)."""

    def _make_guard(real: Callable[[socket.socket, _Address], object]) -> Callable[..., object]:
        def _guard(self: socket.socket, address: _Address) -> object:
            if self.family in _INET_FAMILIES:
                msg = f"hermetic unit lane reached the network: {address!r}"
                raise NetworkReachError(msg)
            return real(self, address)  # genuinely local (AF_UNIX etc.)

        return _guard

    def _guarded_getaddrinfo(*args: object, **kwargs: object) -> object:
        msg = f"hermetic unit lane attempted DNS resolution: {args!r}"
        raise NetworkReachError(msg)

    monkeypatch.setattr(socket.socket, "connect", _make_guard(socket.socket.connect))
    monkeypatch.setattr(socket.socket, "connect_ex", _make_guard(socket.socket.connect_ex))
    monkeypatch.setattr(socket, "getaddrinfo", _guarded_getaddrinfo)
