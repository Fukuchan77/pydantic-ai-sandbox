"""Regression guard: every pydantic-ai-dependent uv lane stays CVE-scanned.

``security.yml``'s ``patterns-pip-audit`` job and
``dependabot.yml``'s pip block are never exercised by pytest at runtime, so
this hermetic static guard pins the "no lane silently drops off the CVE scan"
invariant the same way ``test_ollama_ci_workflows.py`` guards the Ollama
lanes' trigger surface.

``hitl`` is already registered in both files at the time this
guard was written (``security.yml``'s matrix and ``dependabot.yml``'s
directories list), so the two positive tests below are green on creation.
The guard's value is as a **regression gate**, not a red-first TDD artifact
for hitl specifically — the red-first evidence for the underlying detection
mechanism is pinned permanently by
``test_missing_lanes_is_pure_and_detects_a_synthetic_gap`` below (H-2): it
feeds the pure ``missing_lanes()`` function a synthetic set missing a lane
and asserts the function reports it as missing. A future contributor who
deletes a lane from either registration file reproduces that same failure
in the two positive tests.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
SECURITY_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "security.yml"
CODEQL_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "codeql.yml"
DEPENDABOT_CONFIG = REPO_ROOT / ".github" / "dependabot.yml"
PATTERNS_DIR = REPO_ROOT / "patterns"

# The pydantic-ai-dependent lane group
# block): the two framework lanes plus hitl. Application sibling lanes
# (rag/sse/deep-research) are a known, scoped-out gap covered instead by
# security.yml's daily pip-audit cron (see dependabot.yml's comment block).
PYDANTIC_AI_DEPENDENT_LANES: frozenset[str] = frozenset({"pydantic-ai", "llamaindex", "hitl"})


def _load_yaml(path: Path) -> dict[str, Any]:
    """Parse a workflow/config YAML file, asserting it exists and is a mapping."""
    assert path.exists(), f"missing: {path.relative_to(REPO_ROOT)}"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{path.name} did not parse to a top-level mapping"
    return cast("dict[str, Any]", data)


def _discover_uv_lanes() -> frozenset[str]:
    """Enumerate every independent uv lane under patterns/ and patterns/frameworks/.

        A lane is any immediate subdirectory owning its own ``pyproject.toml``.
    This mirrors the
        directory-ownership test that ``mise run patterns:*`` tasks use to fan out.
    """
    lanes = {p.parent.name for p in PATTERNS_DIR.glob("*/pyproject.toml")}
    lanes.update(p.parent.name for p in (PATTERNS_DIR / "frameworks").glob("*/pyproject.toml"))
    return frozenset(lanes)


def _lanes_from_security_matrix() -> frozenset[str]:
    """Return the lane names registered in security.yml's patterns-pip-audit matrix."""
    data = _load_yaml(SECURITY_WORKFLOW)
    jobs = cast("dict[str, Any]", data["jobs"])
    matrix = cast("dict[str, Any]", jobs["patterns-pip-audit"]["strategy"]["matrix"])
    include = cast("list[dict[str, Any]]", matrix["include"])
    return frozenset(entry["lane"] for entry in include)


def _lanes_from_dependabot_pydantic_ai_block() -> frozenset[str]:
    """Return the lane names in dependabot.yml's pydantic-ai-dependent pip block.

    Directory strings look like ``/patterns/frameworks/pydantic-ai`` or
    ``/patterns/hitl``; the lane name is the final path segment.
    """
    data = _load_yaml(DEPENDABOT_CONFIG)
    updates = cast("list[dict[str, Any]]", data["updates"])
    directories: list[str] = []
    for block in updates:
        if block.get("package-ecosystem") == "pip" and "directories" in block:
            directories.extend(cast("list[str]", block["directories"]))
    return frozenset(Path(d).name for d in directories)


def missing_lanes(actual_lanes: frozenset[str], expected_lanes: frozenset[str]) -> frozenset[str]:
    """Pure set-difference: lanes in ``expected_lanes`` absent from ``actual_lanes``.

    Empty result == pass. Kept as a standalone pure function (no file I/O) so
    the detection mechanism itself can be red-tested with synthetic input,
    independent of what the real YAML files currently contain (H-2).
    """
    return expected_lanes - actual_lanes


def test_security_yml_matrix_covers_every_uv_lane() -> None:
    actual = _lanes_from_security_matrix()
    expected = _discover_uv_lanes()
    missing = missing_lanes(actual, expected)
    assert not missing, (
        f"security.yml patterns-pip-audit matrix is missing lane(s) {sorted(missing)}; "
        "a lane with its own pyproject.toml under patterns/ (or patterns/frameworks/) "
        "must have a matching {lane, dir} entry in the matrix include list, or its "
        "lockfile never gets scanned by the daily/dispatch CVE audit."
    )


def test_no_registration_names_a_lane_that_does_not_exist() -> None:
    """A removed lane must leave the audit matrix and Dependabot as well.

    A leftover entry points a job at a missing working directory, which only
    shows up on the daily/dispatch run, not on the PR that removed the lane.
    """
    lanes = _discover_uv_lanes()
    stale_matrix = missing_lanes(lanes, _lanes_from_security_matrix())
    stale_dependabot = missing_lanes(lanes, _lanes_from_dependabot_pydantic_ai_block())
    assert not stale_matrix, f"security.yml audits missing lane(s) {sorted(stale_matrix)}"
    assert not stale_dependabot, f"dependabot.yml lists missing lane(s) {sorted(stale_dependabot)}"


def test_security_yml_hitl_lane_dir_is_correct() -> None:
    data = _load_yaml(SECURITY_WORKFLOW)
    jobs = cast("dict[str, Any]", data["jobs"])
    matrix = cast("dict[str, Any]", jobs["patterns-pip-audit"]["strategy"]["matrix"])
    include = cast("list[dict[str, Any]]", matrix["include"])
    hitl_entries = [entry for entry in include if entry.get("lane") == "hitl"]
    assert hitl_entries, "hitl lane missing from security.yml patterns-pip-audit matrix"
    assert hitl_entries[0]["dir"] == "patterns/hitl", (
        f"hitl lane's `dir` must be patterns/hitl, got {hitl_entries[0]['dir']!r}"
    )


def test_dependabot_pydantic_ai_dependent_block_covers_hitl() -> None:
    actual = _lanes_from_dependabot_pydantic_ai_block()
    missing = missing_lanes(actual, PYDANTIC_AI_DEPENDENT_LANES)
    assert not missing, (
        f"dependabot.yml's pydantic-ai-dependent pip block is missing lane(s) "
        f"{sorted(missing)}; each pydantic-ai-dependent lane (frameworks/pydantic-ai, "
        "frameworks/llamaindex, hitl) must appear under that "
        "block's `directories:` list, or Dependabot never opens a bump PR for it."
    )


def test_missing_lanes_is_pure_and_detects_a_synthetic_gap() -> None:
    """H-2: pin the detection mechanism's red permanently via synthetic input.

    Independent of whatever security.yml/dependabot.yml currently contain,
    feeding `missing_lanes` a synthetic actual-set that omits "hitl" must
    report "hitl" as missing. This is the red-first evidence for the
    mechanism itself, since the two real-file assertions above are green on
    creation (hitl was already registered by).
    """
    synthetic_matrix_include = [
        {"lane": "contracts", "dir": "patterns/contracts"},
        {"lane": "rag", "dir": "patterns/rag"},
    ]
    synthetic_actual = frozenset(entry["lane"] for entry in synthetic_matrix_include)
    synthetic_expected = frozenset({"contracts", "rag", "hitl"})

    missing = missing_lanes(synthetic_actual, synthetic_expected)

    assert missing == frozenset({"hitl"})


def _write_scopes(permissions: object) -> frozenset[str]:
    """Return the permission scopes granted ``write`` in a ``permissions:`` block."""
    if not isinstance(permissions, dict):
        return frozenset()
    block = cast("dict[str, Any]", permissions)
    return frozenset(scope for scope, level in block.items() if level == "write")


def test_security_yml_grants_no_write_scope_at_workflow_level() -> None:
    """Least privilege: a write scope set at the top applies to every job.

    The pip-audit jobs run ``uv sync``, which executes third-party build code;
    they need only ``contents: read``. A write scope belongs on the one job
    that uses it (zizmor ``excessive-permissions``).
    """
    data = _load_yaml(SECURITY_WORKFLOW)
    assert _write_scopes(data.get("permissions")) == frozenset(), (
        "security.yml must not grant a write scope at the workflow level; "
        "declare it on the job that needs it instead"
    )


def test_security_yml_pull_request_write_is_scoped_to_gitleaks() -> None:
    """Only the gitleaks job (its action comments on PRs) holds ``pull-requests: write``."""
    data = _load_yaml(SECURITY_WORKFLOW)
    jobs = cast("dict[str, Any]", data["jobs"])
    holders = {
        name
        for name, job in jobs.items()
        if "pull-requests" in _write_scopes(cast("dict[str, Any]", job).get("permissions"))
    }
    assert holders == {"gitleaks"}, f"pull-requests: write held by {sorted(holders)}"
    gitleaks_permissions = cast("dict[str, Any]", jobs["gitleaks"]["permissions"])
    assert gitleaks_permissions.get("contents") == "read", (
        "job-level permissions replace the workflow block, so gitleaks must keep contents: read"
    )


def test_codeql_yml_scopes_security_events_write_to_each_analyze_job() -> None:
    """``security-events: write`` lives on the analyze jobs, not at workflow level.

    A workflow-level write scope silently extends to any job added later
    (zizmor ``excessive-permissions``). Job-level blocks replace the workflow
    block, so each job must also restate ``contents: read`` and ``actions: read``.
    """
    data = _load_yaml(CODEQL_WORKFLOW)
    assert _write_scopes(data.get("permissions")) == frozenset(), (
        "codeql.yml must not grant a write scope at the workflow level"
    )
    jobs = cast("dict[str, Any]", data["jobs"])
    assert jobs, "codeql.yml defines no jobs"
    for name, job in jobs.items():
        perms = cast("dict[str, Any]", cast("dict[str, Any]", job).get("permissions") or {})
        assert perms.get("security-events") == "write", f"{name}: missing security-events: write"
        assert perms.get("contents") == "read", f"{name}: missing contents: read"
        assert perms.get("actions") == "read", f"{name}: missing actions: read"


def test_ci_yml_scopes_pull_request_write_to_check_job() -> None:
    """``pull-requests: write`` lives on the ``check`` job, not at workflow level.

    ``ci-status`` only inspects job results and needs no write scope. Keeping
    workflow-level permissions read-only prevents write access from silently
    extending to ``ci-status`` or any future job (zizmor ``excessive-permissions``).
    """
    data = _load_yaml(CI_WORKFLOW)
    assert _write_scopes(data.get("permissions")) == frozenset(), (
        "ci.yml must not grant a write scope at the workflow level; "
        "declare it on the job that needs it instead"
    )
    jobs = cast("dict[str, Any]", data["jobs"])
    holders = {
        name
        for name, job in jobs.items()
        if "pull-requests" in _write_scopes(cast("dict[str, Any]", job).get("permissions"))
    }
    assert holders == {"check"}, f"pull-requests: write held by {sorted(holders)}"
    check_permissions = cast("dict[str, Any]", jobs["check"]["permissions"])
    assert check_permissions.get("contents") == "read", (
        "job-level permissions replace the workflow block, so check must keep contents: read"
    )
