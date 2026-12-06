"""H-4 (R4.3) unit tests: two-stage PII masking and fail-closed residual detection."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from patterns_harness.domain import AuditLedgerInput, PiiLeakError
from patterns_harness.guards.pii import PiiMasker


def test_masks_all_five_pii_categories() -> None:
    masker = PiiMasker()
    samples = {
        "email": "Contact alice.smith@example.com for details",
        "phone": "Call +81-90-1234-5678 or 555-234-5678 today",
        "credit_card": "Card 4532-0151-1283-0366 charged",
        "bearer_token": "Authorization: Bearer tok_example_9876543210abcdef",
        "national_id": "Tax ID 123-45-6789 submitted",
    }

    for kind, text in samples.items():
        assert kind in masker.find_raw_pii(text)
        masked = masker.mask_and_verify(text)
        assert f"[REDACTED:{kind.upper()}]" in masked
        assert masker.find_raw_pii(masked) == ()


def test_sanitize_audit_input_masks_non_payload_columns_and_nested_payload() -> None:
    masker = PiiMasker()
    event = AuditLedgerInput(
        occurred_at=datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC),
        actor_id="user:alice@example.com",
        tool_name="notify_555-234-5678",
        decision="denied:Bearer tok_example_abcdef0123456789",
        payload={
            "owner:alice@example.com": "card 4532 0151 1283 0366",
            "nested": {
                "contact:bob@example.com": "ok",
                "items": ["safe", "ssn 123-45-6789", 42, True, None, 1.5],
            },
            "z_key": "ok",
            "a_key": "ok",
        },
    )

    sanitized = masker.sanitize_audit_input(event)

    assert sanitized.actor_id == "user:[REDACTED:EMAIL]"
    assert sanitized.tool_name == "notify_[REDACTED:PHONE]"
    assert sanitized.decision == "denied:[REDACTED:BEARER_TOKEN]"

    parsed = json.loads(sanitized.payload_json)
    assert "owner:[REDACTED:EMAIL]" in parsed
    assert parsed["owner:[REDACTED:EMAIL]"] == "card [REDACTED:CREDIT_CARD]"
    assert parsed["nested"]["contact:[REDACTED:EMAIL]"] == "ok"
    assert parsed["nested"]["items"] == ["safe", "ssn [REDACTED:NATIONAL_ID]", 42, True, None, 1.5]
    # Canonical JSON: keys sorted and compact separators
    assert sanitized.payload_json.index('"a_key"') < sanitized.payload_json.index('"z_key"')
    assert ": " not in sanitized.payload_json
    assert masker.find_raw_pii(sanitized.payload_json) == ()


def test_fail_closed_raises_pii_leak_error_when_raw_pii_remains() -> None:
    # A buggy sanitizer that leaves raw PII behind must trigger PiiLeakError.
    broken_masker = PiiMasker(sanitizer=lambda text: text)

    with pytest.raises(PiiLeakError, match="email"):
        broken_masker.mask_and_verify("leak alice@example.com")

    base_time = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)

    # Leak in actor_id
    with pytest.raises(PiiLeakError):
        broken_masker.sanitize_audit_input(
            AuditLedgerInput(
                occurred_at=base_time,
                actor_id="alice@example.com",
                tool_name="refund",
                decision="allowed",
                payload={},
            )
        )

    # Leak in tool_name
    with pytest.raises(PiiLeakError):
        broken_masker.sanitize_audit_input(
            AuditLedgerInput(
                occurred_at=base_time,
                actor_id="alice",
                tool_name="call_555-234-5678",
                decision="allowed",
                payload={},
            )
        )

    # Leak in decision
    with pytest.raises(PiiLeakError):
        broken_masker.sanitize_audit_input(
            AuditLedgerInput(
                occurred_at=base_time,
                actor_id="alice",
                tool_name="refund",
                decision="Bearer tok_example_abcdef0123456789",
                payload={},
            )
        )

    # Leak in nested payload value
    with pytest.raises(PiiLeakError):
        broken_masker.sanitize_audit_input(
            AuditLedgerInput(
                occurred_at=base_time,
                actor_id="alice",
                tool_name="refund",
                decision="allowed",
                payload={"deep": [{"ssn": "123-45-6789"}]},
            )
        )


def test_clean_audit_strings_and_hashes_are_not_false_positives() -> None:
    masker = PiiMasker()
    sha = "a" * 64
    ts = "2026-12-06T12:34:56.123456+00:00"
    assert masker.find_raw_pii(f"hash={sha} ts={ts} amount=100000") == ()


def test_post_serialization_scan_catches_cross_field_pattern() -> None:
    import re

    masker = PiiMasker(patterns={"joined_secret": re.compile(r'"secret":"leak"')})
    with pytest.raises(PiiLeakError, match="payload_json"):
        masker.sanitize_audit_input(
            AuditLedgerInput(
                occurred_at=datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC),
                actor_id="alice",
                tool_name="refund",
                decision="allowed",
                payload={"secret": "leak"},
            )
        )
