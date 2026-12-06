"""H-3 unit tests: MCP tool definition canonical SHA-256 pinning and rug-pull detection."""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any

import pytest

from patterns_harness.adapters.files import load_pinned_hashes
from patterns_harness.domain import McpToolDefinition
from patterns_harness.guards.mcp_pin import McpPinVerifier, compute_tool_pin

PINS_FILE = Path(__file__).resolve().parents[2] / "pins" / "mcp_tools.json"

REFUND_TOOL = McpToolDefinition(
    name="refund",
    description="Issue a customer refund for an existing order.",
    inputSchema={
        "type": "object",
        "properties": {
            "order_id": {"type": "string"},
            "amount_minor": {"type": "integer", "minimum": 0},
        },
        "required": ["order_id", "amount_minor"],
    },
)


def test_compute_tool_pin_is_canonical_across_key_order_numeric_and_unicode_forms() -> None:
    tool_a = McpToolDefinition(
        name="calc",
        description="caf\u00e9",  # NFC
        inputSchema={
            "z": 1,
            "a": 0,
            "nested": {"b": 2, "a": 1, "label": "caf\u00e9"},
            "items": [1, 0, True, None, "caf\u00e9"],
            "caf\u00e9": 1.5,
        },
    )
    tool_b = McpToolDefinition(
        name="calc",
        description=unicodedata.normalize("NFD", "caf\u00e9"),  # NFD
        inputSchema={
            unicodedata.normalize("NFD", "caf\u00e9"): 1.5,
            "items": [1.0, -0.0, True, None, unicodedata.normalize("NFD", "caf\u00e9")],
            "nested": {
                "label": unicodedata.normalize("NFD", "caf\u00e9"),
                "a": 1.0,
                "b": 2.0,
            },
            "a": -0.0,
            "z": 1.0,
        },
    )

    pin_a = compute_tool_pin(tool_a)
    pin_b = compute_tool_pin(tool_b)
    assert pin_a == pin_b
    assert len(pin_a) == 64


def test_committed_pin_matches_known_tool() -> None:
    pinned = load_pinned_hashes(PINS_FILE)
    verifier = McpPinVerifier(pinned)

    result = verifier.verify(REFUND_TOOL)
    assert result.allowed is True
    assert result.reason == "matched"
    assert result.tool_name == "refund"
    assert result.expected_hash == result.actual_hash


def test_unpinned_and_invalid_pin_formats_are_blocked() -> None:
    verifier = McpPinVerifier({"bad_pin_tool": "NOT_A_64_CHAR_HEX_DIGEST"})

    unpinned = verifier.verify(REFUND_TOOL)
    assert unpinned.allowed is False
    assert unpinned.reason == "unpinned"
    assert unpinned.expected_hash is None

    bad_tool = McpToolDefinition(name="bad_pin_tool", description="desc", inputSchema={})
    invalid = verifier.verify(bad_tool)
    assert invalid.allowed is False
    assert invalid.reason == "invalid_pin"
    assert invalid.expected_hash == "NOT_A_64_CHAR_HEX_DIGEST"


def test_one_character_description_change_triggers_rug_pull_block() -> None:
    pinned = load_pinned_hashes(PINS_FILE)
    verifier = McpPinVerifier(pinned)

    # Single-character modification in description (rug-pull attack)
    mutated = REFUND_TOOL.model_copy(
        update={"description": "Issue a customer refund for an existing order!"}
    )
    assert compute_tool_pin(mutated) != compute_tool_pin(REFUND_TOOL)

    result = verifier.verify(mutated)
    assert result.allowed is False
    assert result.reason == "hash_mismatch"
    assert result.expected_hash == pinned["refund"]
    assert result.actual_hash != result.expected_hash


def test_load_pinned_hashes_rejects_missing_or_malformed_files(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_pinned_hashes(tmp_path / "missing.json")

    bad_list = tmp_path / "list.json"
    bad_list.write_text('["not", "a", "mapping"]', encoding="utf-8")
    with pytest.raises(ValueError, match="mapping"):
        load_pinned_hashes(bad_list)

    bad_val = tmp_path / "bad_val.json"
    bad_val.write_text('{"refund": 123}', encoding="utf-8")
    with pytest.raises(ValueError, match="string"):
        load_pinned_hashes(bad_val)


def test_mcp_pin_nfc_lookup_collision_and_depth_guard() -> None:
    nfc_name = "caf\u00e9_tool"
    nfd_name = unicodedata.normalize("NFD", nfc_name)
    nfc_tool = McpToolDefinition(name=nfc_name, description="desc", inputSchema={})
    nfd_tool = McpToolDefinition(name=nfd_name, description="desc", inputSchema={})
    digest = compute_tool_pin(nfc_tool)

    verifier = McpPinVerifier({nfc_name: digest})
    assert verifier.verify(nfd_tool).allowed is True

    # Colliding NFD/NFC keys in pinned map are rejected on init.
    with pytest.raises(ValueError, match="duplicate"):
        McpPinVerifier({nfc_name: digest, nfd_name: digest})

    # Colliding NFD/NFC keys inside nested inputSchema fail closed instead of silently overwriting.
    nfc_key = "caf\u00e9"
    nfd_key = unicodedata.normalize("NFD", nfc_key)
    colliding_schema_tool = McpToolDefinition(
        name=nfc_name,
        description="desc",
        inputSchema={
            "properties": {
                nfd_key: {"type": "number"},
                nfc_key: {"type": "string"},
            }
        },
    )
    with pytest.raises(ValueError, match="duplicate"):
        compute_tool_pin(colliding_schema_tool)
    with pytest.raises(ValueError, match="duplicate"):
        verifier.verify(colliding_schema_tool)

    # Excessive nesting depth is rejected cleanly with ValueError instead of RecursionError.
    deep: dict[str, Any] = {"leaf": 1}
    for _ in range(70):
        deep = {"next": deep}
    deep_tool = McpToolDefinition.model_construct(
        name="deep",
        description="desc",
        input_schema=deep,
    )
    with pytest.raises(ValueError, match="depth"):
        compute_tool_pin(deep_tool)
