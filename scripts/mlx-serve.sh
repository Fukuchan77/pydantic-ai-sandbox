#!/usr/bin/env bash
# Start an MLX model server on an Apple Silicon Mac, only while it is needed.
#
#   bash scripts/mlx-serve.sh mlx-lm   [model] [server args...]
#   bash scripts/mlx-serve.sh vllm-mlx [model] [server args...]
#
# The model defaults to MLX_MODEL_NAME. The server runs in a throwaway `uvx`
# environment: it is not a project dependency, so uv.lock, pip-audit and Dependabot
# do not see it. Raise the pinned versions below by hand, after checking them.
set -euo pipefail

MLX_LM_VERSION=0.32.2
VLLM_MLX_VERSION=0.7.0
port="${MLX_PORT:-8080}"

die() {
  echo "mlx-serve: $1" >&2
  exit 1
}

[ "$(uname -s)" = "Darwin" ] && [ "$(uname -m)" = "arm64" ] \
  || die "needs an Apple Silicon Mac (run it on macOS itself, not in a container)."
macos="$(sw_vers -productVersion)"
[ "${macos%%.*}" -ge 15 ] || die "needs macOS 15 or later (found ${macos}); the MLX wheels start there."

server="${1:-mlx-lm}"
[ "$#" -gt 0 ] && shift

model="${MLX_MODEL_NAME:-}"
if [ "$#" -gt 0 ] && [ "${1#-}" = "$1" ]; then
  model="$1"
  shift
fi
[ -n "$model" ] || die "no model: set MLX_MODEL_NAME or pass a Hugging Face repo id."

echo "mlx-serve: Ollama keeps a model in memory for a while; 'ollama ps' shows it, 'ollama stop <model>' frees it." >&2

uvx_args=(--python 3.13 --exclude-newer "24 hours")
case "$server" in
  mlx-lm)
    # mlx_lm.server defaults to 512 output tokens, which a thinking model uses up.
    exec uvx "${uvx_args[@]}" --from "mlx-lm==${MLX_LM_VERSION}" mlx_lm.server \
      --model "$model" --host 127.0.0.1 --port "$port" --max-tokens 8192 "$@"
    ;;
  vllm-mlx)
    # Granite 4.2 writes <function=...> blocks: the qwen3_coder parser reads them,
    # vllm-mlx's "granite" parser (JSON arrays) does not. Override for other models.
    exec uvx "${uvx_args[@]}" --from "vllm-mlx==${VLLM_MLX_VERSION}" vllm-mlx serve "$model" \
      --host 127.0.0.1 --port "$port" \
      --enable-auto-tool-choice --tool-call-parser "${MLX_TOOL_CALL_PARSER:-qwen3_coder}" "$@"
    ;;
  *)
    die "unknown server '${server}' (mlx-lm | vllm-mlx)."
    ;;
esac
