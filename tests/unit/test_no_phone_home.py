"""Running an agent locally must not contact outside services on its own."""

from __future__ import annotations

import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_mise_turns_the_pydantic_ai_version_check_off() -> None:
    config = tomllib.loads((REPO_ROOT / "mise.toml").read_text(encoding="utf-8"))

    assert config["env"]["PYDANTIC_AI_NO_VERSION_CHECK"] == "1"
