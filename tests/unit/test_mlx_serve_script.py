"""``scripts/mlx-serve.sh``: macOS-only launcher for the optional MLX servers.

``uname`` / ``sw_vers`` / ``uvx`` are replaced by stubs on ``PATH``, so this runs on any
OS and starts nothing.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "mlx-serve.sh"
DUMMY_MODEL = "dummy-org/dummy-mlx-model"


def _run(
    tmp_path: Path,
    *args: str,
    system: str = "Darwin",
    machine: str = "arm64",
    macos: str = "26.1",
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    stubs = {
        "uname": f'[ "$1" = "-s" ] && echo {system} || echo {machine}',
        "sw_vers": f"echo {macos}",
        "uvx": 'printf "%s\\n" "$@"',
    }
    for name, body in stubs.items():
        stub = tmp_path / name
        stub.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        stub.chmod(0o755)
    return subprocess.run(  # noqa: S603
        ["/bin/bash", str(SCRIPT), *args],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", **(env or {})},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("system", "machine", "macos"),
    [("Linux", "arm64", "26.1"), ("Darwin", "x86_64", "26.1"), ("Darwin", "arm64", "14.7")],
)
def test_unsupported_host_is_refused(tmp_path: Path, system: str, machine: str, macos: str) -> None:
    result = _run(tmp_path, "mlx-lm", DUMMY_MODEL, system=system, machine=machine, macos=macos)

    assert result.returncode != 0
    assert result.stdout == ""


def test_missing_model_is_refused(tmp_path: Path) -> None:
    result = _run(tmp_path, "mlx-lm")

    assert result.returncode != 0
    assert "MLX_MODEL_NAME" in result.stderr


def test_mlx_lm_is_pinned_and_bound_to_loopback(tmp_path: Path) -> None:
    result = _run(tmp_path, "mlx-lm", env={"MLX_MODEL_NAME": DUMMY_MODEL})

    assert result.returncode == 0, result.stderr
    argv = result.stdout.splitlines()
    assert "mlx-lm==0.32.2" in argv
    assert argv[argv.index("--host") + 1] == "127.0.0.1"
    assert argv[argv.index("--port") + 1] == "8080"
    assert argv[argv.index("--model") + 1] == DUMMY_MODEL


def test_vllm_mlx_uses_the_qwen_style_tool_parser(tmp_path: Path) -> None:
    result = _run(tmp_path, "vllm-mlx", DUMMY_MODEL, "--reasoning-parser", "qwen3")

    assert result.returncode == 0, result.stderr
    argv = result.stdout.splitlines()
    assert "vllm-mlx==0.7.0" in argv
    assert argv[argv.index("--host") + 1] == "127.0.0.1"
    assert argv[argv.index("--port") + 1] == "8080"
    assert argv[argv.index("--tool-call-parser") + 1] == "qwen3_coder"
    assert argv[-2:] == ["--reasoning-parser", "qwen3"]


def test_unknown_server_is_refused(tmp_path: Path) -> None:
    assert _run(tmp_path, "llama", DUMMY_MODEL).returncode != 0
