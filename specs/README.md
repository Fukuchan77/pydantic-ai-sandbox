# specs

このディレクトリは設計・検証の**履歴**です。現行の設計の正本ではありません。コード・設定・文書から spec のパス・番号・要件 ID を引用しません(`AGENTS.md` の spec 参照規則、`tests/unit/test_no_spec_references.py` が検査)。必要な情報は各 README・`docs/` に書きます。

## アーカイブ済み

完了した spec は `archive/` に移し、各ディレクトリの `ARCHIVED.md` に「参照不要」と現行情報の場所を書いています。

| 場所 | 内容 |
| --- | --- |
| `archive/001-agentic-platform/` | FastAPI + Pydantic AI の基盤(チャットエンドポイント・設定・LLM ファクトリ・可観測性) |
| `archive/002-watsonx-provider/` | watsonx プロバイダ |
| `archive/003-litellm-integration/` | LiteLLM 統合 |
| `archive/005-cross-platform/` | クロスフレームワーク・パターン集の基盤 |
| `archive/006-2a-cross-platform/` | パターン契約(`patterns/contracts`) |
| `archive/007-2b-cross-platform/` | RAG 応用レイヤ |
| `archive/008-2c-cross-platform/` | SSE 配信レイヤ |
| `archive/009-deep-research/` | Deep Research パターン |
| `archive/010-context-engineering/` | コンテキスト・エンジニアリング |
| `archive/011-eval-graders/` | 評価グレーダ契約 |
| `archive/012-agentic-ai-design/` | Human-in-the-Loop ハーネス(`patterns/hitl`) |
| `archive/013-agentic-ai-security/` | HITL のセキュリティ強化 |
| `archive/015-harness-design-verification/` | ハーネス設計の検証レーン(`patterns/harness`) |
| `archive/016-remove-beeai-lane/` | BeeAI レーンの削除 |
| `archive/017-python-315-floor/` | Python の下限を 3.15 に上げる |

## 進行中

| 場所 | 状態 |
| --- | --- |
| `019-ollama-tool-output/` | 実装と Mac の実機確認が済み。承認が未了です |
| `014-hub-python-beta-lane/` | 承認が未設定のため、アーカイブしていません |
| `018-macos-mlx-local/` | 実装済み。承認と、`gemma4:e4b-mlx` の確認が未了です |

## 記録(番号なし)

`best-practices-review/`、`ci-strategy-review/`、`document-review/`、`inputs/`、`security-review/` はレビュー・入力の記録で、その場所に残します。
