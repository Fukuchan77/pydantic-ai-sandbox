# pydantic-ai-sandbox

A sandbox repository for experimenting with **Pydantic AI V2 + FastAPI + multi-provider LLM routing**. Local SDD governance lives in `.sdd/memory/constitution.md`; enforceable repository rules live in tests, `mise.toml`, CI configuration, and `AGENTS.md`.

## Role: the Python beta-verification lane

As of 2026-10-03 this repository is the **Python beta-verification lane** for the
[`vaz-agentic-ai-next`](https://github.com/Fukuchan77/vaz-agentic-ai-next) hub, whose
`services/api/` is the single source of truth for the production FastAPI + Pydantic AI
lane (hub ADR-0007). New Python versions (3.16 next), pydantic-ai beta features, and dependency
majors the hub holds back are tried **here first**. Results reach the hub only through the
intake procedure in the hub's `docs/dependency-policy.md` §8 — never by copying files over.

- Python floor: every project here is on 3.15, while the hub's `services/api` stays on 3.14
  because `onnxruntime` (pulled in by `chromadb`) has no cp315 wheel.
  History: [docs/slowapi-replacement-plan.md](docs/slowapi-replacement-plan.md) (2026-10-03; the slowapi / Python 3.13
  holds it targeted are already lifted in the hub).
- The pattern catalog under [`patterns/`](patterns/README.md) stays here as reference material.
  Its LlamaIndex lane (`patterns/frameworks/llamaindex`) is
  **frozen for comparison only**: keep it green, but do not extend it.

> **Note:** `.sdd/` and `CLAUDE.md` are git-ignored, locally-generated SDD
> artifacts (`AGENTS.md` **is** committed and is the shared agent guide) (see [.gitignore](.gitignore)) — they are not present in a fresh
> clone. References to them below point at these local-only files.

## Onboarding

The fastest path from a fresh clone to a green quality-gate run:

```bash
git clone <repo-url> pydantic-ai-sandbox
cd pydantic-ai-sandbox
mise install            # provisions Python 3.15 and uv (mise.toml)
mise run setup          # equivalent to: uv sync && uv run pre-commit install
cp .env.example .env    # then fill in any secrets you need locally
mise run check          # lint + format-check + pyright + pytest (Constitution V)
```

The root project needs no compiler. `patterns/rag` builds `tree-sitter` from source until it
publishes a cp315 wheel, so that lane needs a C compiler.

`mise run setup` is the canonical bootstrap; it is intentionally idempotent so
re-running after pulling main is safe.

## Day-to-day commands

All quality gates flow through `mise` — never invoke bare `ruff` / `pyright` /
`pytest` (Constitution V / `CLAUDE.md`). Available tasks:

| Task                          | Purpose                                                        |
| ----------------------------- | -------------------------------------------------------------- |
| `mise run lint`               | `ruff check .`                                                 |
| `mise run format`             | `ruff format --check .`                                        |
| `mise run typecheck`          | `pyright` (strict, Python 3.15)                                |
| `mise run test`               | `pytest` (asyncio auto mode)                                   |
| `mise run check`              | Aggregate gate — lint + format + typecheck + test              |
| `mise run check:static`       | Aggregate gate without tests (what CI pairs with `cov:xml`)    |
| `mise run cov`                | Coverage-gated run (`fail_under` ratchet)                      |
| `mise run cov:xml`            | Same, plus `coverage.xml` for the CI diff-coverage comment     |
| `mise run pre-commit:default` | Run the default pre-commit stage on all files                  |
| `mise run pre-commit:manual`  | Run the manual stage (pytest / pip-audit)                      |
| `mise run hub:verify`         | Verify an immutable hub commit on Python 3.14/3.15 in scratch  |
| `mise run test:integration`   | Live-Ollama integration lane (sets `RUN_INTEGRATION_OLLAMA=1`) |
| `mise run test:integration:pre-push` | The same lane exactly as the pre-push hook runs it       |

Run a single test file under the same ground rules:

```bash
uv run pytest tests/unit/test_config.py::test_some_case
```

## Switching LLM providers

Provider selection is **env-var driven**; nothing about the choice lives in
code. Edit `.env` (copied from [.env.example](.env.example)) and toggle:

```dotenv
LLM_PROVIDER=ollama       # ollama | mlx | watsonx | anthropic | bedrock | fallback
OLLAMA_MODEL_NAME=...     # required when LLM_PROVIDER=ollama
FALLBACK_ORDER=ollama     # required when LLM_PROVIDER=fallback
```

On an Apple Silicon Mac, `mlx` (`MLX_MODEL_NAME`) points at an MLX server you start only when
needed, next to the resident Ollama: see [docs/macos-mlx.md](docs/macos-mlx.md).

`Settings` (loaded by `pydantic-settings`) validates env at startup and
fail-fasts on missing required variables. Model IDs are
**never** hardcoded in `src/` — see `CLAUDE.md` "Model-ID hygiene"
and the `forbid-hardcoded-model-ids` pre-commit hook for the enforced rule.

## Running the FastAPI app

The app entry point is `pydantic_ai_sandbox.main:app` (defined in
[src/pydantic_ai_sandbox/main.py](src/pydantic_ai_sandbox/main.py)).

```bash
mise run dev      # uvicorn + --reload (development)
mise run serve    # uvicorn on 0.0.0.0:8000 (production-style, no reload)

# Equivalent without mise:
uv run uvicorn pydantic_ai_sandbox.main:app --reload --env-file .env
uv run uvicorn pydantic_ai_sandbox.main:app --host 0.0.0.0 --port 8000 --env-file .env
```

## Integration testing against a live Ollama

The Ollama lane is opt-in to keep the default `pytest` run hermetic.

```bash
# Ensure ollama is running locally:
ollama serve &
ollama pull granite4.1:8b   # or whatever OLLAMA_MODEL_NAME is pinned to

# Then either:
mise run test:integration                       # uses mise's preset env
# or, equivalently:
RUN_INTEGRATION_OLLAMA=1 uv run pytest tests/integration
```

### The lane runs on `git push`, not in CI

Live 8B inference is slow and environment-bound, so it is **not** a GitHub
Actions gate. It runs from a `pre-push` hook instead
([scripts/pre-push-ollama.sh](scripts/pre-push-ollama.sh)), wired through
pre-commit's pre-push stage:

```bash
mise run setup   # required once on an existing clone: installs .git/hooks/pre-push
```

The hook probes the daemon first and **warns-and-skips when nothing is
listening**, so a docs-only push from a machine without Ollama is never
blocked. Controls:

| Variable / flag             | Effect                                                  |
| --------------------------- | ------------------------------------------------------- |
| `REQUIRE_OLLAMA_PREPUSH=1`  | Treat a missing daemon as a hard failure instead of skip |
| `SKIP_OLLAMA_PREPUSH=1`     | Skip the lane even when the daemon is up                 |
| `SKIP=ollama-integration`   | pre-commit's own per-hook skip variable                  |
| `git push --no-verify`      | Bypass every pre-push hook                               |

## CI cost policy

GitHub Actions usage is deliberately constrained (see the header comment in
each workflow for the full rationale):

| Workflow                          | Triggers                                             |
| --------------------------------- | ---------------------------------------------------- |
| `ci.yml`                          | pull request + manual dispatch                       |
| `patterns-ci.yml`                 | pull request (patterns paths) + manual dispatch      |
| `security.yml`                    | pull request + **daily** pip-audit + weekly gitleaks |
| `codeql.yml`                      | pull request + manual dispatch (SAST, no schedule)   |
| `dependency-review.yml`           | pull request only (diffs added deps against advisories) |
| `python-prerelease-lane.yml`      | manual dispatch + PR touching the lane files (informational CPython prerelease lane, no cron) |
| `integration-ollama.yml`          | manual dispatch only (runs pre-push locally instead) |
| `patterns-integration-ollama.yml` | manual dispatch only                                 |
| `integration-watsonx.yml`         | manual dispatch only (metered SaaS)                  |

Rules of thumb: nothing is scheduled except security scanning; no workflow
re-runs a commit on push-to-main because the pull-request run already gated it;
`ci.yml` runs the test suite exactly once. These invariants are pinned by
[tests/unit/test_ci_usage_policy.py](tests/unit/test_ci_usage_policy.py) and
`tests/unit/test_ollama_ci_workflows.py`, so an edit that quietly re-inflates
the budget fails the suite.

### Required checks

The `protect-main` ruleset should require exactly these checks. Each of them runs on every pull
request with no path filter, so none can be skipped into a permanent "pending":

| Check | Workflow |
| --- | --- |
| `CI status` | `ci.yml` (aggregates `mise run check:static + cov:xml`) |
| `pip-audit (PyPI Advisory DB)` | `security.yml` |
| `gitleaks (secret scan)` | `security.yml` |
| `CodeQL analyze (python)` | `codeql.yml` |
| `dependency-review` | `dependency-review.yml` |

Do **not** require `patterns-ci.yml` or `python-prerelease-lane.yml` jobs: they are path-filtered,
so a PR that does not touch those paths never reports them.
[tests/unit/test_ci_usage_policy.py](tests/unit/test_ci_usage_policy.py) pins that `CI status`
exists, uses `if: always()` and needs every other `ci.yml` job.

## Specs and process

Non-trivial features flow through the SDD pipeline:

```
/sdd-init → /sdd-spec → /sdd-plan → /sdd-tasks → /sdd-impl
         → /sdd-validate-impl → /sdd-reflect
```

Reviews live under `.sdd/reviews/`;
[specs/README.md](specs/README.md) indexes the spec records, which are history rather than current design. For
small, contained changes use `/dev` instead.
