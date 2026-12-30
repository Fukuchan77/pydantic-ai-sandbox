# macOS の MLX 構成(任意)

Apple Silicon の Mac だけで使う任意の設定です。使わなければ、何も変わりません。

| 系統 | 使う場面 | 起動 | アプリの設定 |
| --- | --- | --- | --- |
| Ollama(常駐) | ふだんの開発 | Ollama アプリ | `LLM_PROVIDER=ollama` |
| `mlx-lm`(任意起動) | エージェント検証、最新の Hugging Face MLX モデル | `mise run mlx:serve` | `LLM_PROVIDER=mlx` |
| `vllm-mlx`(任意起動) | 同時リクエスト(continuous batching)の検証 | `mise run mlx:serve:vllm` | `LLM_PROVIDER=mlx` |

MLX のサーバーは macOS 上で直接動かします(コンテナからは GPU を使えません)。必要なのは
Apple Silicon と macOS 15 以上です。どちらも `127.0.0.1:8080` で待ち受けるので、同時には起動しません
(`vllm-mlx` の既定の 8000 はこのアプリが使います。変えるときは `MLX_PORT` と `MLX_BASE_URL`)。

## 常駐: Ollama

```bash
ollama pull gemma4:e4b-mlx        # 9.5GB。メモリが少なければ e2b-mlx(7.5GB)
```

`.env`:

```dotenv
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL_NAME=gemma4:e4b-mlx
```

文脈長の既定は小さいので、エージェント用途では増やして Ollama アプリを再起動します。

```bash
launchctl setenv OLLAMA_CONTEXT_LENGTH 16384
```

**注意: Ollama の構造化出力とツール呼び出し。** `/chat` は Ollama に JSON スキーマの構造化出力
(`response_format`)とツール定義(`search_kb`)を同時に送ります。Ollama の MLX エンジンには、
構造化出力を無視する([#16563](https://github.com/ollama/ollama/issues/16563))、空白を出し続けて
終わらない([#18567](https://github.com/ollama/ollama/issues/18567)、`gemma4:e2b-mlx` で報告)
という報告がありました。Ollama `0.40.26` の実機確認では、空白の無限出力は起きずスキーマに沿った
JSON が返るものの、`gemma4:e2b-mlx` は `search_kb` ツールを呼び出さずに応答するため
`mise run test:integration` は失敗します(2 回連続)。同版の GGUF(`granite4.2:8b`)でも
`Cannot use response_format or json_schema with tools.`(HTTP 400)が返るため、ツール呼び出しと
構造化出力を併用するエージェント検証には、下の `LLM_PROVIDER=mlx`(`mlx-lm` / `vllm-mlx`)を使ってください。

## 任意起動: MLX サーバー

メモリを空けてから起動します(`ollama ps` で常駐中のモデルを確認し、`ollama stop <モデル>`)。

```bash
export MLX_MODEL_NAME=ibm-granite/granite-4.2-8b-q4-mlx   # 4.95GB
mise run mlx:serve                                        # 初回はパッケージとモデルを取得
```

モデルは引数でも指定できます: `mise run mlx:serve -- <Hugging Face の repo id>`。
続けて書いた引数はサーバーに渡ります。

別のターミナルで、`.env` を切り替えてアプリを起動します。

```dotenv
LLM_PROVIDER=mlx
MLX_MODEL_NAME=ibm-granite/granite-4.2-8b-q4-mlx   # サーバーに渡したものと同じ id
CHAT_REQUEST_TIMEOUT=180                           # 既定の 30 秒では足りないことがあります
```

Granite 4.2 は思考モードが既定で有効です。速さを優先するなら切ります(`mlx-lm`):

```bash
mise run mlx:serve -- --chat-template-args '{"enable_thinking": false}'
```

### `vllm-mlx` を使う場合

```bash
mise run mlx:serve:vllm -- "$MLX_MODEL_NAME" --reasoning-parser qwen3
```

- ツール呼び出しのパーサーは既定で `qwen3_coder` です。Granite 4.2 は `<function=...>` 形式で
  出力するため、`vllm-mlx` の `granite` パーサー(JSON 配列を読む)では拾えません。
  ほかのモデルでは `MLX_TOOL_CALL_PARSER` で変えます。
- `--reasoning-parser` はモデルに合わせます。思考モードを切るときは付けないでください。
- 依存の `pillow` に、修正版のない CVE-2026-137940(`ImageMath` のクラッシュ)があります。
  `mlx-lm` の依存にはありません。

## エージェント検証

サーバーを起動した状態で実行します(`.env` は読まないので、環境変数で渡します)。

```bash
LLM_PROVIDER=mlx MLX_MODEL_NAME="$MLX_MODEL_NAME" CHAT_REQUEST_TIMEOUT=180 \
  mise run test:integration:mlx
```

構造化出力はツール呼び出し(`final_result`)で受け取ります。`mlx-lm` のサーバーは
`response_format` と `tool_choice` を読まないため、Ollama のような強制はできません。
小さいモデルは、ツールを呼ばずに文章で答えて失敗することがあります。

## 版と安全性

- 版は `scripts/mlx-serve.sh` で固定しています(`mlx-lm` 0.32.2、`vllm-mlx` 0.7.0)。`vllm-mlx` 0.7.0 は
  `mlx-lm` 0.32 未満を要求するので、`uvx` の別々の環境で動かします。
- プロジェクトの依存ではないため、`uv.lock`・`pip-audit`・Dependabot の対象外です。版は手で上げます。
- `mlx_lm.server` は本番向けではありません(基本的なセキュリティ確認だけ)。`--host` を
  `127.0.0.1` から変えないでください。
- `FALLBACK_ORDER` に `mlx` は入れられません。

## 実機での確認結果

Apple Silicon Mac(16GB RAM、macOS 27.3、Ollama `0.40.26`)で 2026-12-30 に確認した結果です。

- [x] `mise run mlx:serve`(`mlx-lm` 0.32.2)と `mise run mlx:serve:vllm`(`vllm-mlx` 0.7.0、
      `--reasoning-parser qwen3`)が `ibm-granite/granite-4.2-8b-q4-mlx` で起動する
- [x] `mise run test:integration:mlx` が、それぞれのサーバーで通る(`mlx-lm`: 37.59s、`vllm-mlx`: 57.78s)
- [x] 16GB RAM での収まりを確認: `ibm-granite/granite-4.2-8b-q4-mlx`(4.95GB)は Ollama 停止状態で動作。
      `gemma4:e2b-mlx` は 7.4GB / 100% GPU / context 4096 で動作
- [ ] `gemma4:e4b-mlx`(9.5GB)と `OLLAMA_CONTEXT_LENGTH=16384` のメモリ収まり確認(未実施)
- [ ] Ollama での `mise run test:integration` — Ollama `0.40.26` では `gemma4:e2b-mlx` が
      `search_kb` を呼ばず失敗(2/2)、GGUF の `granite4.2:8b` も `response_format` と `tools` の併用で
      HTTP 400 となり失敗(`gemma4:e4b-mlx` は未確認)

## ハブへの取り込み

`vaz-agentic-ai-next` への提案は、上の確認が済むまで保留します。取り込む候補は、ローカル MLX
サーバー向けのツール呼び出し出力の設定と、Ollama の MLX 版タグの構造化出力の注意です。
