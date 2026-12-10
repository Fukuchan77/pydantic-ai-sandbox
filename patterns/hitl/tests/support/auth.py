"""Test authenticators for the HITL app (spec 013 R10).

``route_authenticator`` is a *test double*: it identifies the caller by the
route they hit (``/run`` -> a plain requester, ``/resume`` -> a distinct
approver) so pre-R5 round-trip tests keep exercising the same flows without
threading headers through every call. ``header_authenticator`` reads
``X-Subject`` / ``X-Roles`` and is what the requester/approver-separation
tests use to impersonate specific principals. Neither ships in ``src``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import HTTPException

from patterns_hitl.auth import APPROVER_ROLE, Principal

if TYPE_CHECKING:
    from fastapi import Request

__all__ = ["header_authenticator", "route_authenticator"]


def route_authenticator(request: Request) -> Principal:
    """Return a requester on ``/run`` and a different approver on ``/resume``."""
    if request.url.path == "/resume":
        return Principal(subject="approver-bob", roles=frozenset({APPROVER_ROLE}))
    return Principal(subject="requester-alice")


def header_authenticator(request: Request) -> Principal:
    """Build a principal from ``X-Subject`` / ``X-Roles`` (comma-separated); 401 without a subject."""
    subject = request.headers.get("x-subject")
    if not subject:
        raise HTTPException(status_code=401, detail="unauthenticated")
    roles = frozenset(r for r in request.headers.get("x-roles", "").split(",") if r)
    return Principal(subject=subject, roles=roles)
