"""Filesystem loaders for plaintext Cedar policies and typed schemas."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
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
