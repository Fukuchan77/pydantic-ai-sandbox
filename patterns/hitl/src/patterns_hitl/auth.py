"""Caller identity seam for requester/approver separation (spec 013 R10).

The lane does not authenticate anyone itself -- it has no user store, token
format or IdP. Instead :func:`patterns_hitl.app.create_app` requires an
injected :data:`Authenticator`, which turns a request into a verified
:class:`Principal` (typically by validating a JWT or trusting a gateway
header the gateway signs) or raises ``HTTPException(401)``. The lane then
enforces two rules on top of that identity:

* ``/resume`` needs a principal holding :data:`APPROVER_ROLE`;
* the approver's ``subject`` must differ from the ``/run`` requester's.

There is deliberately no default authenticator: a missing one would silently
re-open the self-approval hole this seam exists to close.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import Request  # runtime alias target for Authenticator

__all__ = ["APPROVER_ROLE", "Authenticator", "Principal"]

APPROVER_ROLE = "approver"


@dataclass(frozen=True)
class Principal:
    """An authenticated caller.

    Attributes:
        subject: Stable, verified identifier (e.g. the JWT ``sub``). Compared
            verbatim for the requester != approver rule, so it must be unique
            per human/service identity.
        roles: Roles granted by the identity provider, never by the request body.
    """

    subject: str
    roles: frozenset[str] = frozenset()

    def is_approver(self) -> bool:
        """Return whether this principal holds :data:`APPROVER_ROLE`."""
        return APPROVER_ROLE in self.roles


Authenticator = Callable[[Request], Principal | Awaitable[Principal]]
