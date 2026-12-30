# 018-macos-mlx-local

## Project Description

macOS(Apple Silicon)限定の任意設定として、ローカル推論を 2 系統で併用できるようにする。
常駐基盤は Ollama のまま使い、エージェント検証や最新の Hugging Face MLX モデルを回すときだけ
`mlx-lm` または `vllm-mlx` のサーバーを起動する。依頼者はリポジトリ所有者 `Fukuchan77`(2026-12-29)。

## Requirements

1. WHEN `LLM_PROVIDER=mlx`, THE app SHALL `MLX_BASE_URL` の OpenAI 互換サーバーへ、
   `MLX_MODEL_NAME` のモデル名で Chat Completions を送る。
2. IF `LLM_PROVIDER=mlx` かつ `MLX_MODEL_NAME` が未設定, THEN THE app SHALL 起動時に失敗する。
3. THE mlx プロバイダ SHALL 構造化出力をツール呼び出しで受け取り、`response_format` と
   強制の `tool_choice` を要求しない(`mlx-lm` のサーバーが解釈しないため)。
4. THE mlx プロバイダ SHALL `OPENAI_API_KEY` と `OPENAI_BASE_URL` を読まない。
5. THE app SHALL `FALLBACK_ORDER` に含まれる `mlx` を起動時に拒否する(任意起動のサーバーで、
   Ollama と出力モードが異なるため)。
6. THE 起動スクリプト SHALL Apple Silicon の macOS 15 以上でだけ、指定した版のサーバーを
   `127.0.0.1` に起動する。プロジェクトの依存関係と lockfile には追加しない。
7. THE 文書 SHALL Mac の実機で未確認の項目を、未確認と明記する。
8. THE 常駐の Ollama の設定と、他のプロバイダの挙動は変えない。
