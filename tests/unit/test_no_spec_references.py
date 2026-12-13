"""Guard: shipped code, config and docs must not cite spec records.

Completed specs are archived under ``specs/archive/`` and are not to be
referenced; whatever a reader needs lives in the docs themselves. This test
scans every tracked file outside the spec records and fails on a reference to
a spec path or number, a requirement ID, or a spec-process file.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

EXEMPT_PREFIXES = "specs/"
EXEMPT_SUFFIXES = (".lock", ".png", ".jpg", ".svg", ".ico", ".gz")
EXEMPT_FILES = {
    "docs/cross-repo-adoption-backlog.md",
    "tests/unit/test_no_spec_references.py",
}

REFERENCE = re.compile(
    r"specs/(?:0\d\d|archive)"
    r"|\bSpecs? ?0\d\d\b"
    r"|\bReq(?:uirement)?s? \d+\.\d+"
    r"|(?<![-\w])(?:research|tasks|spec)\.md\b"
    r"|(?<![-\w])plan\.md\b"
    r"|\bSC-\d{3}\b"
    r"|\bAD-\d+\b"
    r"|\bPlan §"
)


def _tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"],  # noqa: S607
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [line for line in out.splitlines() if line]


def _scanned() -> list[str]:
    return [
        f
        for f in _tracked_files()
        if not f.startswith(EXEMPT_PREFIXES)
        and not f.endswith(EXEMPT_SUFFIXES)
        and f not in EXEMPT_FILES
        and (ROOT / f).is_file()
    ]


def test_guard_scans_something() -> None:
    """A guard that scans nothing passes for the wrong reason."""
    assert len(_scanned()) > 50


def test_no_spec_references_outside_spec_records() -> None:
    """No tracked file outside ``specs/`` cites a spec record."""
    hits: list[str] = []
    for f in _scanned():
        try:
            text = (ROOT / f).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if REFERENCE.search(line):
                hits.append(f"{f}:{n}: {line.strip()[:100]}")
    assert not hits, "spec references found:\n" + "\n".join(hits[:40])
