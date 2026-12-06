"""Smoke, toolchain, and hermetic-guard tests for the harness lane."""

from __future__ import annotations

import importlib
import importlib.metadata
import socket
import sys

import pytest

from tests.support import NetworkReachError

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
