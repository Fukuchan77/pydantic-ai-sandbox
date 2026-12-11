#!/usr/bin/env bash
# Run every lane's gates on a prerelease CPython (3.15 beta, 3.16 alpha) and print one Markdown row per lane.
# Informational: the exit code is 0 unless the arguments are wrong. A red lane is a finding for
# docs/python-prerelease/, not a failed merge gate (spec 014 Requirement 6).
#
# Usage: verify-python-prerelease.sh --python 3.15 [--lane PATH ...]
# Each lane is its own uv project, so each gets its own throw-away environment (the checked-in
# .venv directories and .python-version files are never touched).
set -uo pipefail

python_series=""
lanes=()
while (($#)); do
  case "$1" in
    --python) python_series=${2:-}; shift 2 ;;
    --lane) lanes+=("${2:-}"); shift 2 ;;
    *) printf 'Unknown option: %s\n' "$1" >&2; exit 2 ;;
  esac
done
if [[ ! $python_series =~ ^3\.[0-9]+$ ]]; then
  printf 'Usage: %s --python 3.15|3.16 [--lane PATH ...]\n' "$0" >&2
  exit 2
fi
if ((${#lanes[@]} == 0)); then
  lanes=(. patterns/contracts patterns/deep-research patterns/harness patterns/hitl patterns/rag
    patterns/rate-limit patterns/sse patterns/frameworks/beeai patterns/frameworks/llamaindex
    patterns/frameworks/pydantic-ai)
fi

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

if ! uv python install "$python_series" >"$scratch/install.log" 2>&1; then
  printf 'CPython %s is not installable here: %s\n' "$python_series" "$(tail -n 1 "$scratch/install.log")"
  exit 0
fi
interpreter=$(uv python find "$python_series" 2>/dev/null)
printf 'Interpreter: %s\n\n' "$("$interpreter" --version 2>&1)"
printf '| Lane | sync | ruff | pyright | pytest |\n| --- | --- | --- | --- | --- |\n'

result() { if "$@" >>"$log" 2>&1; then printf 'pass'; else printf 'FAIL'; fi; }

for lane in "${lanes[@]}"; do
  dir="$repo_root/$lane"
  name=${lane#patterns/}
  [[ $lane == . ]] && name=root
  log="$scratch/${name//\//_}.log"
  : >"$log"
  export UV_PROJECT_ENVIRONMENT="$scratch/venv-${name//\//_}"
  cd "$dir" || continue
  sync=$(result uv sync --all-groups --locked --python "$python_series")
  if [[ $sync == pass ]]; then
    ruff=$(result uv run --no-sync ruff check .)
    pyright=$(result uv run --no-sync pyright)
    pytest=$(result uv run --no-sync pytest -q -p no:cacheprovider)
  else
    ruff=skip pyright=skip pytest=skip
  fi
  printf '| %s | %s | %s | %s | %s |\n' "$name" "$sync" "$ruff" "$pyright" "$pytest"
  if [[ $sync == FAIL ]]; then
    printf '\n<!-- %s sync: %s -->\n' "$name" "$(grep -E 'error|Failed|ERROR' "$log" | head -n 2 | tr '\n' ' ')" >&2
  fi
done
