"""Filesystem loaders for plaintext Cedar policies, schemas, and MCP pins."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def load_text_policies(directory: Path) -> str:
    """Load and concatenate all plaintext ``.cedar`` policy files in deterministic order."""
    if not directory.is_dir():
        msg = f"policy directory does not exist: {directory}"
        raise FileNotFoundError(msg)

    policy_files = sorted(p for p in directory.glob("*.cedar") if p.is_file())
    if not policy_files:
        msg = f"no .cedar policy files found in {directory}"
        raise FileNotFoundError(msg)

    return "\n\n".join(path.read_text(encoding="utf-8") for path in policy_files)


def load_schema_text(path: Path) -> str:
    """Load a Cedar typed schema file as UTF-8 text."""
    if not path.is_file():
        msg = f"schema file does not exist: {path}"
        raise FileNotFoundError(msg)
    return path.read_text(encoding="utf-8")


def load_pinned_hashes(path: Path) -> Mapping[str, str]:
    """Load committed MCP tool SHA-256 pin mappings from a JSON object file."""
    if not path.is_file():
        msg = f"MCP pin file does not exist: {path}"
        raise FileNotFoundError(msg)

    raw: Any = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        msg = f"MCP pin file must contain a JSON object mapping: {path}"
        raise ValueError(msg)

    mapping = cast("dict[Any, Any]", raw)
    result: dict[str, str] = {}
    for key, value in mapping.items():
        if not isinstance(key, str) or not isinstance(value, str):
            msg = f"MCP pin entries must map string tool names to string hashes: {key!r}"
            raise ValueError(msg)
        result[key] = value
    return result
