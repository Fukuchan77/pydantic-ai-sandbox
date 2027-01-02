# Docs — Implementation Best-Practice Guides

公式(IBM / Anthropic / Google)の AI Agent / Agentic AI 定義・ベストプラクティスに対する本
リポジトリの検証で挙がった
**実装ベストプラクティスの改善提案を実際のコードへ適用した結果**を、原則・実装・テストの形で
まとめたガイド集。

各ガイドは「公式が何を推奨するか」→「本リポジトリのどのコードがどう実演するか(ファイルパス + 抜粋)」
→「どうテスト/実行するか」の順で読める。

## ガイド一覧

| ガイド | 適用した原則 | 公式ソース | 実演コード |
|--------|------------|-----------|-----------|
| [macos-mlx.md](./macos-mlx.md) | (任意・macOS 限定)常駐の Ollama と、任意起動の `mlx-lm` / `vllm-mlx` の併用手順。公式の原則集ではなく運用手順 | — | `scripts/mlx-serve.sh` / `llm/providers/mlx.py` |
| [tool-design.md](./tool-design.md) | ツール設計: namespacing / トークン効率(pagination・filter・truncation)/ `response_format`(concise・detailed) | Anthropic "Writing tools for agents" | `patterns/frameworks/pydantic-ai/src/patterns_pydantic_ai/tool_design.py` |
| [context-engineering.md](./context-engineering.md) | コンテキスト工学: structured note-taking / compaction /「最小の高信号トークン集合」 | Anthropic "Effective context engineering" | `patterns/deep-research/src/patterns_deep_research/notes.py` |

## 計画

| ガイド | 内容 |
|--------|------|
| [slowapi-replacement-plan.md](./slowapi-replacement-plan.md) | `vaz-agentic-ai-next/services/api` の 3 つの据え置き(`fastapi<0.137` / `starlette<1.0` / Python 3.13)を一括で外すための slowapi 置き換え計画と、本リポジトリでの検証レーン |

## ハブへの取り込み

| ガイド | 内容 |
|--------|------|
| [hub-intake-2026-10.md](./hub-intake-2026-10.md) | 本リポジトリで検証した変更のうち `vaz-agentic-ai-next/services/api` へ取り込めるもの。slowapi 置き換えの PR チェックリストと罠、starlette の `--ignore-vuln` 5 件、Python 3.14 / 3.15 の判断、ブランチ `claude/laughing-ritchie-87q19c` の差分の仕分け(取り込む / 考え方だけ / 取り込まない) |
| [hub-intake-2026-12-harness.md](./hub-intake-2026-12-harness.md) | `patterns/harness/` で検証した Agentic AI ハーネス設計 5 項目（H-1 Cedar 引数レベル認可・H-2 時間窓累積ガード・H-3 MCP ツール定義ピン留め・H-4 ハッシュ連鎖監査台帳＋PII マスキング・H-5 `import-linter` 4 層契約）の Evidence ledger、ハブ側制約照合（single-writer 則・`RECIPIENT_ALLOWLIST`・ADR-0001/0011）、および `pip-audit`・撤退条件サマリ |

## 横断レビュー

| ガイド | 内容 |
|--------|------|
| [doc-starter-intake-2027-01.md](./doc-starter-intake-2027-01.md) | 姉妹の `agentic-doc-starter` の実装で得た知見のうち、本リポジトリに当てはめたものと残したもの |
| [cross-repo-adoption-backlog.md](./cross-repo-adoption-backlog.md) | 兄弟リポジトリ(`fastapi-pydantic-ai-agent` / `vaz-ai-next` / `vaz-agentic-ai-next`)との横断検証。本 repo が出す資産と取り込む項目。全文の正本は `vaz-agentic-ai-next/docs/cross-repo-adoption-review.md` |

## 設計方針(なぜデモとして追加したか)

本リポジトリの 6 パターン契約は導入時点の形で**凍結**され、フレームワーク lane 間の
ドリフトテスト・カバレッジゲート(`fail_under=98`)・pyright strict で守られている。改善提案を
凍結済みの契約へ直接ねじ込むのではなく、既存の**拡張シーム**に接続する形で「実行可能・テスト付き」
のデモとして追加した:

- ツール設計デモは、autonomous-agent ループの `allowed_tools: Sequence[Tool]`(最小権限の注入シーム)
  に差し込める `Tool` Protocol 準拠ツールとして実装。
- コンテキスト工学デモは、sub-researcher の reflect ループが使う `_results_digest` と
  **同一シグネチャ**の `compact_digest` を提供し、1 行差し替えで接続できる。

凍結済み契約・他 lane・ドリフト README には手を入れていない。
