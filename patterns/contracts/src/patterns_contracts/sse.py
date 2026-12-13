"""SSE delivery-layer event contracts (-2c).

This module is the single source of truth for the five agent-execution event
models and the ``SseEvent`` discriminated union; the normative copy also lives
in ``patterns/sse/README.md`` fenced block, asserted equal by the single-point
drift test once the ``sse`` README is registered. The SSE lane
(``patterns_sse``) imports these via the ``patterns/contracts`` path dependency
rather than duplicating them.

SSE is a *delivery-infrastructure application layer*, not one of the six
workflow patterns. Each event carries a ``type: Literal[...]`` discriminator
that doubles as the SSE ``event:`` name; ``SseEvent`` is the tagged
union pydantic dispatches on, so the wire ``data:`` JSON round-trips back to the
exact member.

Security: the field set is deliberately minimal. No model carries the
raw prompt, full traceback, or any credential -- ``ToolCalledEvent.args_json``
and ``ErrorEvent.message`` are sanitized summaries the *producer* is responsible
for keeping secret-free. The contract stays a plain, dependency-zero shape; the
sanitization is enforced upstream, not as a field constraint here.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

__all__ = [
    "CompletedEvent",
    "ErrorEvent",
    "SseEvent",
    "StepStartedEvent",
    "TokenEvent",
    "ToolCalledEvent",
]


class StepStartedEvent(BaseModel):
    """An execution step began (e.g. ``classify`` / ``answer``)."""

    type: Literal["step_started"] = "step_started"
    step: str = Field(description="Name of the step that started (e.g. classify / answer).")


class ToolCalledEvent(BaseModel):
    """A tool was invoked during execution."""

    type: Literal["tool_called"] = "tool_called"
    tool: str = Field(description="Name of the invoked tool.")
    args_json: str = Field(
        description="Sanitized JSON string of the call arguments; no secrets."
    )


class TokenEvent(BaseModel):
    """An incremental output token (fixed chunks make it deterministic)."""

    type: Literal["token"] = "token"
    text: str = Field(description="The incremental token text.")


class CompletedEvent(BaseModel):
    """Final output; a terminal marker that ends the stream cleanly."""

    type: Literal["completed"] = "completed"
    output: str = Field(description="The final agent output.")


class ErrorEvent(BaseModel):
    """A run-time error; a terminal marker that ends the stream."""

    type: Literal["error"] = "error"
    message: str = Field(description="Exception summary; no full traceback or credentials.")


SseEvent = Annotated[
    StepStartedEvent | ToolCalledEvent | TokenEvent | CompletedEvent | ErrorEvent,
    Field(discriminator="type"),
]
"""Discriminated union of the five SSE events, tagged by ``type``.

The ``event:`` name on the wire is the active member's ``type`` discriminator
; ``TypeAdapter(SseEvent).validate_json`` reverses a ``data:`` line back
to the matching model. The drift parser skips this ``Annotated`` alias (it is
neither a model class nor a ``Literal``), matching the ``ApprovalHook`` Callable
alias precedent."""
