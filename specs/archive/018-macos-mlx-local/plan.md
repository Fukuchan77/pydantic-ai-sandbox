# 018-macos-mlx-local — Plan

- `config.py`: `LLMProvider` に `mlx`、`mlx_base_url`(既定 `http://localhost:8080/v1`)、`mlx_model_name`。
- `llm/providers/mlx.py`: `OpenAIChatModel` + `OpenAIProvider`。プロファイルで
  `supports_json_schema_output` と `supports_forced_tool_choice` を無効にする。API キーは固定の代用値。
  `OllamaProvider` の流用は、`NativeOutput` が `response_format` を要求するので使わない。
- `scripts/mlx-serve.sh` + `mise run mlx:serve`: `uvx` の隔離環境(Python 3.13)で起動する。
  `mlx-lm` と `vllm-mlx` は `mlx-lm` の要求版が重ならないので、環境を分ける。
- 手順は `docs/macos-mlx.md`。
