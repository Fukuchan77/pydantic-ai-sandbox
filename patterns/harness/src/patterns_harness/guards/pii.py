"""Two-stage PII masking with fail-closed residual scanning (H-4, R4.3)."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from patterns_harness.domain import JsonValue, PiiLeakError, SanitizedAuditInput

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from patterns_harness.domain import AuditLedgerInput

DEFAULT_PII_PATTERNS: dict[str, re.Pattern[str]] = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "bearer_token": re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    "credit_card": re.compile(r"(?<![A-Za-z0-9])(?:\d{4}[- ]?){3}\d{4}(?![A-Za-z0-9])"),
    "national_id": re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"),
    "phone": re.compile(r"(?<!\d)(?:\+\d{1,3}[- ]?)?\d{2,4}[- ]\d{3,4}[- ]\d{4}(?!\d)"),
}


class PiiMasker:
    """Masks raw PII patterns and raises ``PiiLeakError`` if any raw pattern remains."""

    def __init__(
        self,
        *,
        patterns: Mapping[str, re.Pattern[str]] | None = None,
        sanitizer: Callable[[str], str] | None = None,
    ) -> None:
        self._patterns: dict[str, re.Pattern[str]] = (
            dict(patterns) if patterns is not None else dict(DEFAULT_PII_PATTERNS)
        )
        self._sanitizer = sanitizer

    def find_raw_pii(self, text: str) -> tuple[str, ...]:
        """Return the names of all PII patterns currently matching ``text``."""
        return tuple(
            kind for kind, pattern in self._patterns.items() if pattern.search(text) is not None
        )

    def mask_and_verify(self, text: str) -> str:
        """Apply irreversible PII redaction and verify no raw PII pattern remains."""
        if self._sanitizer is not None:
            masked = self._sanitizer(text)
        else:
            masked = text
            for kind, pattern in self._patterns.items():
                masked = pattern.sub(f"[REDACTED:{kind.upper()}]", masked)

        leaked = self.find_raw_pii(masked)
        if leaked:
            msg = f"raw PII pattern(s) remained after masking: {', '.join(leaked)}"
            raise PiiLeakError(msg)
        return masked

    def _sanitize_json_value(self, value: JsonValue) -> JsonValue:
        if isinstance(value, str):
            return self.mask_and_verify(value)
        if isinstance(value, list):
            return [self._sanitize_json_value(item) for item in value]
        if isinstance(value, dict):
            return {
                self.mask_and_verify(key): self._sanitize_json_value(val)
                for key, val in value.items()
            }
        return value

    def sanitize_audit_input(self, event: AuditLedgerInput) -> SanitizedAuditInput:
        """Mask all text columns and recursive payload entries, then re-verify fail-closed."""
        actor_id = self.mask_and_verify(event.actor_id)
        tool_name = self.mask_and_verify(event.tool_name)
        decision = self.mask_and_verify(event.decision)

        sanitized_payload = self._sanitize_json_value(event.payload)
        payload_json = json.dumps(
            sanitized_payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )

        # Final independent row-wide residual check (guards against boundary concatenation).
        for column_name, column_value in (
            ("actor_id", actor_id),
            ("tool_name", tool_name),
            ("decision", decision),
            ("payload_json", payload_json),
        ):
            leaked = self.find_raw_pii(column_value)
            if leaked:
                msg = f"raw PII remained in {column_name}: {', '.join(leaked)}"
                raise PiiLeakError(msg)

        return SanitizedAuditInput(
            occurred_at=event.occurred_at,
            actor_id=actor_id,
            tool_name=tool_name,
            decision=decision,
            payload_json=payload_json,
        )
