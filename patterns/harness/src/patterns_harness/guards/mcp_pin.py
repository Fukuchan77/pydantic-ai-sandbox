"""MCP tool definition canonical SHA-256 pinning and verification (H-3, R3.1-R3.2)."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import unicodedata
from typing import TYPE_CHECKING

from patterns_harness.domain import JsonValue, PinVerificationResult

if TYPE_CHECKING:
    from collections.abc import Mapping

    from patterns_harness.domain import McpToolDefinition

_HEX_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _canonicalize_json(value: JsonValue) -> JsonValue:
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, bool) or value is None or isinstance(value, int):
        return value
    if isinstance(value, float):
        if value == 0.0:
            return 0
        if value.is_integer():
            return int(value)
        return value
    if isinstance(value, list):
        return [_canonicalize_json(item) for item in value]
    return {
        unicodedata.normalize("NFC", key): _canonicalize_json(val) for key, val in value.items()
    }


def compute_tool_pin(tool: McpToolDefinition) -> str:
    """Compute canonical SHA-256 hex digest over ``name``, ``description``, and ``inputSchema``."""
    canonical_payload = {
        "description": unicodedata.normalize("NFC", tool.description),
        "inputSchema": _canonicalize_json(tool.input_schema),
        "name": unicodedata.normalize("NFC", tool.name),
    }
    encoded = json.dumps(
        canonical_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class McpPinVerifier:
    """Fail-closed verifier matching MCP tool definitions against committed SHA-256 pins."""

    def __init__(self, pinned_hashes: Mapping[str, str]) -> None:
        self._pinned_hashes = dict(pinned_hashes)

    def verify(self, tool: McpToolDefinition) -> PinVerificationResult:
        """Verify ``tool`` against committed pins, blocking unpinned, invalid, or altered tools."""
        actual_hash = compute_tool_pin(tool)
        expected_hash = self._pinned_hashes.get(tool.name)

        if expected_hash is None:
            return PinVerificationResult(
                allowed=False,
                tool_name=tool.name,
                actual_hash=actual_hash,
                expected_hash=None,
                reason="unpinned",
            )

        if not _HEX_SHA256_RE.fullmatch(expected_hash):
            return PinVerificationResult(
                allowed=False,
                tool_name=tool.name,
                actual_hash=actual_hash,
                expected_hash=expected_hash,
                reason="invalid_pin",
            )

        if hmac.compare_digest(actual_hash, expected_hash):
            return PinVerificationResult(
                allowed=True,
                tool_name=tool.name,
                actual_hash=actual_hash,
                expected_hash=expected_hash,
                reason="matched",
            )

        return PinVerificationResult(
            allowed=False,
            tool_name=tool.name,
            actual_hash=actual_hash,
            expected_hash=expected_hash,
            reason="hash_mismatch",
        )
