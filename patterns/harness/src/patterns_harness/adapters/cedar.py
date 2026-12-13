"""Cedar argument-level authorization adapter (H-1, R1.1-R1.3).

Isolates all ``cedarpy`` calls and fail-closed exception conversion inside the
``adapters`` layer so inner layers only interact with strict domain models.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, cast

import cedarpy

from patterns_harness.domain import RESERVED_CEDAR_CONTEXT_KEYS, AuthzDecision

if TYPE_CHECKING:
    from collections.abc import Callable

    from patterns_harness.domain import ToolCallRequest


def _build_policy_id_map(policies: str) -> dict[str, str]:
    """Map Cedar positional policy IDs (e.g. ``policy0``) to ``@id`` annotations."""
    try:
        raw_json = cedarpy.policies_to_json_str(policies)
        parsed: Any = json.loads(raw_json)
    except Exception:  # noqa: BLE001 — malformed policy text is handled fail-closed on authorize()
        return {}

    static_policies: dict[str, Any] = parsed.get("staticPolicies", {})
    mapping: dict[str, str] = {}
    for positional_id, body in static_policies.items():
        raw_annotations: Any = body.get("annotations")
        if isinstance(raw_annotations, dict):
            annotations_map = cast("dict[str, Any]", raw_annotations)
            semantic_id: Any = annotations_map.get("id")
            if isinstance(semantic_id, str) and semantic_id:
                mapping[str(positional_id)] = semantic_id
    return mapping


def _build_cedar_request(request: ToolCallRequest) -> dict[str, Any]:
    context: dict[str, str | int | bool] = {
        **request.arguments,
        "amount_minor": request.amount_minor,
        "user_role": request.user_role,
    }
    return {
        "principal": {"type": "Harness::User", "id": request.user_id},
        "action": {"type": "Harness::Action", "id": "invoke_tool"},
        "resource": {"type": "Harness::Tool", "id": request.tool_name},
        "context": context,
    }


class CedarAuthorizer:
    """Fail-closed Cedar policy authorizer backed by ``cedarpy``."""

    def __init__(
        self,
        policies: str,
        schema: str,
        *,
        evaluator: Callable[..., Any] | None = None,
    ) -> None:
        self._policies = policies
        self._schema = schema
        default_evaluator: Callable[..., Any] = cedarpy.is_authorized  # pyright: ignore[reportUnknownMemberType,reportUnknownVariableType]  # cedarpy.pyi annotates request/entities with bare dict
        self._evaluator: Callable[..., Any] = (
            evaluator if evaluator is not None else default_evaluator
        )
        self._id_map = _build_policy_id_map(policies)

    def authorize(self, request: ToolCallRequest) -> AuthzDecision:
        """Evaluate tool-call authorization against Cedar policies and typed schema."""
        if RESERVED_CEDAR_CONTEXT_KEYS & request.arguments.keys():
            return AuthzDecision(
                allowed=False,
                decision="deny",
                fail_closed_reason="reserved_context_key_override",
            )

        cedar_request = _build_cedar_request(request)
        try:
            raw_result: Any = self._evaluator(
                cedar_request,
                self._policies,
                [],
                schema=self._schema,
            )
            diagnostics: Any = raw_result.diagnostics
            reasons = tuple(self._id_map.get(str(r), str(r)) for r in diagnostics.reasons)
            errors = tuple(str(e) for e in diagnostics.errors)
            raw_decision: Any = raw_result.decision
        except Exception as exc:  # noqa: BLE001 — any evaluator failure is a fail-closed DENY on any evaluator failure
            return AuthzDecision(
                allowed=False,
                decision="deny",
                fail_closed_reason=f"evaluator_exception:{type(exc).__name__}",
            )

        if errors:
            return AuthzDecision(
                allowed=False,
                decision="deny",
                reasons=reasons,
                errors=errors,
                fail_closed_reason="cedar_diagnostics_errors",
            )

        if raw_decision == cedarpy.Decision.NoDecision:
            return AuthzDecision(
                allowed=False,
                decision="deny",
                reasons=reasons,
                errors=errors,
                fail_closed_reason="cedar_no_decision",
            )

        if raw_decision == cedarpy.Decision.Allow:
            return AuthzDecision(
                allowed=True,
                decision="allow",
                reasons=reasons,
                errors=(),
            )

        return AuthzDecision(
            allowed=False,
            decision="deny",
            reasons=reasons,
            errors=(),
        )
