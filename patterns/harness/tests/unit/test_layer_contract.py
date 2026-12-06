"""H-5: Isolated verification of the one-way 4-layer import-linter contract.

Copies ``pyproject.toml`` and ``src/patterns_harness`` into ``tmp_path`` so
reverse-import and unclassified-module mutations never touch the real source
tree. Runs the same ``lint-imports`` console script used by ``mise`` and CI.
"""

from __future__ import annotations

import ast
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import patterns_harness

LANE_ROOT = Path(__file__).resolve().parents[2]
SRC_PACKAGE = LANE_ROOT / "src" / "patterns_harness"
PYPROJECT_FILE = LANE_ROOT / "pyproject.toml"
CONTRACT_NAME = "One-way harness layer hierarchy"


def _tree_digest(root: Path) -> str:
    hasher = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = path.relative_to(root).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()


def _copy_project(tmp_path: Path) -> Path:
    project = tmp_path / "harness_copy"
    project.mkdir()
    shutil.copy2(PYPROJECT_FILE, project / "pyproject.toml")
    shutil.copytree(
        SRC_PACKAGE,
        project / "src" / "patterns_harness",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return project


def _run_lint_imports(project: Path) -> subprocess.CompletedProcess[str]:
    lint_imports_bin = Path(sys.executable).parent / "lint-imports"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(project / "src")
    return subprocess.run(  # noqa: S603
        [str(lint_imports_bin), "--config", str(project / "pyproject.toml")],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_clean_copy_passes_layer_contract_without_mutating_source_tree(tmp_path: Path) -> None:
    before = _tree_digest(SRC_PACKAGE)
    project = _copy_project(tmp_path)

    result = _run_lint_imports(project)

    assert result.returncode == 0, f"lint-imports failed:\n{result.stdout}\n{result.stderr}"
    assert CONTRACT_NAME in result.stdout
    assert _tree_digest(SRC_PACKAGE) == before


def test_reverse_import_from_domain_to_orchestration_fails_contract(tmp_path: Path) -> None:
    before = _tree_digest(SRC_PACKAGE)
    project = _copy_project(tmp_path)

    # Inject a reverse import in the isolated copy only.
    domain_violation = project / "src" / "patterns_harness" / "domain" / "reverse_violation.py"
    domain_violation.write_text(
        "import patterns_harness.orchestration\n",
        encoding="utf-8",
    )

    result = _run_lint_imports(project)
    combined = f"{result.stdout}\n{result.stderr}"

    assert result.returncode != 0, f"Expected reverse import to fail contract:\n{combined}"
    assert CONTRACT_NAME in combined
    assert "patterns_harness.domain" in combined
    assert "patterns_harness.orchestration" in combined
    assert _tree_digest(SRC_PACKAGE) == before


def test_unclassified_top_level_module_fails_exhaustive_contract(tmp_path: Path) -> None:
    before = _tree_digest(SRC_PACKAGE)
    project = _copy_project(tmp_path)

    stray = project / "src" / "patterns_harness" / "unclassified_stray.py"
    stray.write_text("VALUE = 1\n", encoding="utf-8")

    result = _run_lint_imports(project)
    combined = f"{result.stdout}\n{result.stderr}"

    assert result.returncode != 0, f"Expected unclassified module to fail exhaustive:\n{combined}"
    assert CONTRACT_NAME in combined
    assert _tree_digest(SRC_PACKAGE) == before


def test_root_package_init_is_empty_and_has_no_imports() -> None:
    assert patterns_harness.__all__ == []
    init_file = SRC_PACKAGE / "__init__.py"
    tree = ast.parse(init_file.read_text(encoding="utf-8"), filename=str(init_file))
    import_nodes = [
        node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
    ]
    assert import_nodes == [], f"Unexpected imports in __init__.py: {import_nodes}"
