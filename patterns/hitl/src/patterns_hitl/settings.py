"""Environment-driven configuration for the HITL support agent (Task 4.2).

Follows the same fail-fast ``pydantic_settings.BaseSettings`` pattern as the
root app's ``pydantic_ai_sandbox.config.Settings``: env vars are validated
once at construction time rather than threaded through call sites as bare
strings (Req 12.1 -- no model id is ever hardcoded in source).
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class HitlSettings(BaseSettings):
    """Runtime policy knobs for the HITL lane, loaded from the environment.

    Attributes:
        risk_threshold_usd: Amount above which ``apply_discount`` requires
            human approval (Req 5.4) and above which the output validator
            rejects an unapproved action plan (Req 3.5).
        model_name: Live model identifier for the gated Ollama integration
            lane (Task 8) only; unit tests never read this (Req 12.1).
        max_prompt_chars: Upper bound on ``POST /run``'s ``prompt`` (spec 013
            R12); same default as the root app's ``ChatRequest.message``.
        session_ttl_seconds: Lifetime of a stored session since its last write.
        max_sessions: Maximum live sessions before the oldest is evicted.
    """

    model_config = SettingsConfigDict(env_prefix="HITL_")

    risk_threshold_usd: float = 50.0
    model_name: str | None = None
    max_prompt_chars: int = Field(default=8192, ge=1)
    session_ttl_seconds: float = Field(default=900.0, gt=0)
    max_sessions: int = Field(default=1000, ge=1)
