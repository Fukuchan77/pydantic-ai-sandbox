# 019-ollama-tool-output

## Project Description

`/chat` は Ollama に `response_format`(JSON スキーマ)とツール `search_kb` を同時に送っていた。
Ollama 0.40.26 の実機では、llama.cpp 版が HTTP 400 を返し、MLX 版はツールを呼ばない。
構造化出力をツール呼び出しで受ける形にする。依頼者はリポジトリ所有者 `Fukuchan77`(2026-12-30 の実機報告)。

## Requirements

1. THE chat agent SHALL 構造化出力をツール呼び出し(`final_result`)で受け、`response_format` を送らない。
2. WHEN `LLM_PROVIDER=fallback`, THE chat agent SHALL 構築できる
   (`FallbackModel` には単一のプロファイルがないので、参照しない)。
3. THE `POST /chat` の応答の形と `search_kb` ツールは変えない。
