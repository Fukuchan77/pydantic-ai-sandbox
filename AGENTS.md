# AGENTS.md

`.gitignore` excludes `CLAUDE.md` and `.sdd/` — the home of this project's design
docs and constitution — so a fresh clone has no agent-facing contract at all. That
exclusion is a deliberate choice, not an oversight: this project's stance is that
enforceable rules belong in **tests**, not prose, and this file does not reopen
that decision. See `tests/unit/test_ci_usage_policy.py`,
`tests/unit/test_no_hardcoded_model_ids.py`,
`tests/unit/test_security_workflow_lanes.py`, and
`patterns/contracts/tests/unit/test_contract_drift.py` for what "rules-as-tests"
looks like here — those are the actual source of truth for what is and is not
allowed, and they will fail loudly if you violate them.

This file carries only the handful of "why"s a test cannot express: the reasoning
behind a few structural decisions that would otherwise look arbitrary, or worse,
look like something you should "fix" by undoing them.

## Why `patterns/` has no vendored code (Constitution Principle III)

Principle III forbids vendoring: copying a dependency's or a sibling lane's code
wholesale into this repository. When two lanes need the same behavior (e.g. the
`observability.py` tracing shim duplicated across the `llamaindex` and `rag`
lanes), the correct move is for each lane to **re-implement it independently
against the same contract**, not to copy-paste or symlink one lane's module into
another.

If you are asked to "reduce duplication" between lanes, do not vendor or share
files across lane boundaries. The only sanctioned form of sharing is
`patterns/contracts` — a real dependency each lane installs, containing pure
`pydantic` models and nothing else (see the "no vendoring" reasoning again in
`patterns/contracts/README.md`).

## Why quality gates run through one command (Constitution Principle V)

Principle V requires a **single entry point** for quality gates: `mise run check`
runs lint, format, typecheck, and test as one aggregate gate, and both local
development and CI (`.github/workflows/ci.yml`) invoke that same entry point
rather than each reimplementing the step list. The point is not "these four
checks happen to run" — it's that there is exactly one place that defines what
"green" means, so CI and a developer's machine can never silently diverge on
what passes.

If you add a new check, wire it into the `mise` task that gates `check`, not as
a parallel step bolted only onto CI (or only onto a pre-commit hook).

## Why prerelease CPython is verified here, not in the learning repos

This repository is the verification class (hub `docs/dependency-policy.md` §9.8): newer
interpreters (3.15 beta, 3.16 alpha once uv offers it) are tried with
`scripts/verify-python-prerelease.sh` and the informational `python-prerelease-lane.yml`, and the
dated results live in `docs/python-prerelease/`. The lane has no cron on purpose:
`test_ci_usage_policy.py` keeps scheduled workflows for security scans only.

## Why `patterns/` is split into 8 independent lanes instead of one workspace

This is not an organizational preference — it is a hard constraint. Every lane
but one floors at Python 3.14 (the former 3.13 floor/`<3.14` cap of beeai,
llamaindex, rag, deep-research and contracts was lifted 2026-12-11: beeai-framework
0.1.39 declares `>=3.11,<4.0` and every gate is green on 3.14), but `rate-limit`
requires `>=3.15` and carries uncapped fastapi/starlette on purpose. A single `uv`
workspace requires one resolution that satisfies every member simultaneously, and
`>=3.14` ∩ `>=3.15` forces the whole workspace onto 3.15 — where the beeai lane
cannot install yet (litellm → `fastuuid` has no cp315 wheel and its maturin build
fails) and the lanes' conflicting dependency pins would also have to be reconciled.

Each lane (`contracts`, `frameworks/{beeai,llamaindex,pydantic-ai}`, `rag`, `sse`,
`deep-research`, `hitl`, and the Python 3.15 `rate-limit` verification lane) is therefore its own independent `uv` project with its
own lockfile, its own `.python-version`, and its own CI job. Do not try to
collapse them into one workspace or one lockfile "for consistency" — that
reintroduces the exact conflict this split exists to avoid. Cross-lane sharing
goes through `patterns/contracts` (a path dependency), never through a shared
workspace root.

## Spec reference rule

Completed specs move to `archive/` under `specs/` with an `ARCHIVED.md` saying they are not to be referenced. Code, config and docs never cite spec paths, numbers, requirement IDs or spec-process files (`plan`, `research`, `tasks`); put what a reader needs in the docs themselves. `tests/unit/test_no_spec_references.py` enforces this.
