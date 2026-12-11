# Cross-Framework Agent Patterns（Spec 005-cross-platform）

PydanticAI・BeeAI Framework・LlamaIndex Workflows を横断した
エージェント実装ベストプラクティス・パターン集。同一の**パターン契約**
（Pydantic モデル + エントリポイント）を3フレームワークで実装比較する。

## 二軸タクソノミー

縦軸 = Anthropic「Building Effective Agents」のワークフロー分類、
横軸 = IBM の粒度区分（**AI Agent** = 単一タスク構成要素 / **Agentic AI** =
複数エージェントのオーケストレーション）。

| Anthropic パターン | IBM 粒度 | 状態 |
|---|---|---|
| **Prompt Chaining** | Agentic AI（逐次ステップ＋ゲート） | ✅ [prompt-chaining/](prompt-chaining/README.md) |
| **Routing** | Agentic AI（分類器→専門家の協調） | ✅ [routing/](routing/README.md) |
| **Parallelization** | Agentic AI（sectioning / voting の fan-out） | ✅ [parallelization/](parallelization/README.md) |
| **Orchestrator-Workers** | Agentic AI（動的計画→並列実行→統合） | ✅ [orchestrator-workers/](orchestrator-workers/README.md) |
| **Evaluator-Optimizer** | Agentic AI（生成器⇄評価器ループ） | ✅ [evaluator-optimizer/](evaluator-optimizer/README.md) |
| **Autonomous Agent** | Agentic AI（ツールループ＋ガードレール） | ✅ [autonomous-agent/](autonomous-agent/README.md) |
| 単一エージェント（構造化出力・型付きツール） | AI Agent | ルートアプリ `src/pydantic_ai_sandbox` が参照実装 |

> Anthropic の中核主張（逐語）: "Consistently, the most successful
> implementations weren't using complex frameworks or specialized
> libraries. Instead, they were building with simple, composable
> patterns." — 本パターン集は各フレームワークの**最小プリミティブ**で
> パターンを組む方針を踏襲する。

## 応用レイヤー（RAG）

上記6パターンは Anthropic「Building Effective Agents」の**ワークフロー分類**
であるのに対し、**RAG はワークフローパターンではない**。検索→生成→引用検証を
LlamaIndex の役割分担（チャンク化 / インデックス化 / 検索 / 生成）で組む
**応用レイヤ**であり、ワークフロー6表とは別軸として索引する（Spec 007 R10.2）。

| 応用パターン | 構成 | レーン | 状態 |
|---|---|---|---|
| **RAG（検索拡張生成）** | Docling チャンク化 → in-memory `VectorStoreIndex` → 決定論検索 → 引用付き生成 → 引用検証 | `patterns/rag/`（`frameworks/` 外の独立 uv レーン, Python 3.14） | ✅ [rag/](rag/README.md) |

> RAG は単一フレームワーク（LlamaIndex）内の**役割分担**を主題とするため、
> 3フレームワーク横断比較の対象ではなく、`frameworks/` 兄弟ではない独立レーン
> `patterns/rag/` に配置する（specs/007-2b-cross-platform/research.md ADR-1）。
> 契約（`RetrievedChunk` / `Citation` / `RagAnswer`）は他パターンと同じ
> [contracts/](contracts/README.md) に集約し、同一ドリフトテストで正本一致を検知する。

## 応用レイヤー（SSE 配信）

RAG と同じく、**SSE 配信もワークフローパターンではない**。エージェント実行の
進行イベント（ステップ開始 / ツール呼び出し / トークン / 完了 / エラー）を
FastAPI + sse-starlette `EventSourceResponse` で **Server-Sent Events として
ストリーム配信**する**配信インフラの応用レイヤ**であり、ワークフロー6表とは
別軸として索引する（Spec 008 R9.2）。

| 応用パターン | 構成 | レーン | 状態 |
|---|---|---|---|
| **SSE 配信（エージェントイベントのストリーミング）** | 型付きイベント判別共用体 `SseEvent` → `to_sse` ワイヤ写像 → `EventSourceResponse` 逐次配信 → 切断/キャンセル時のジェネレータ確実停止・リソース解放 → 受信側 `parse_sse_events` 逆写像 | `patterns/sse/`（`frameworks/` 外の独立 uv レーン, Python 3.14） | ✅ [sse/](sse/README.md) |

> SSE は**配信インフラ**（クライアント↔サーバのストリーミング転送）の応用で
> あり、エージェントの思考様式を定める Anthropic ワークフロー6パターンとは
> 直交する。配信対象エージェントは DI seam（関数注入）で受け取り、レーン src は
> フレームワーク非結合に保つ（NFR-3、specs/008-2c-cross-platform/research.md
> ADR-2）。イベント契約（`StepStartedEvent` / `ToolCalledEvent` / `TokenEvent` /
> `CompletedEvent` / `ErrorEvent` と判別共用体 `SseEvent`）は他パターンと同じ
> [contracts/](contracts/README.md) に集約し、同一ドリフトテストで正本
> （[sse/README.md](sse/README.md)）== パッケージ実体の一致を検知する（R2.2）。

## 応用レイヤー（Deep Research / Multi-Agent オーケストレーション）

RAG・SSE と同じく、**Deep Research もワークフローパターンではない**。lead エージェントが
クエリを分解（brief→plan）し、**有界並列の sub-researcher** がそれぞれ独立コンテキストで
search→read→reflect の反復ループを回して引用付き `Finding` を返し、report writer が
`ResearchReport` に統合する、**Agentic AI（Multi-Agent System）の応用レイヤ**であり、
ワークフロー6表とは別軸として索引する（Spec 009）。

| 応用パターン | 構成 | レーン | 状態 |
|---|---|---|---|
| **Deep Research（マルチエージェント調査）** | lead（brief/plan）→ `max_researchers` で cap した並列 researcher（`asyncio.gather`）→ 有界 search→read→reflect ループ＋`SearchProvider` seam → 引用 grounding（dangling/empty loud-fail）→ report 合成 | `patterns/deep-research/`（`frameworks/` 外の独立 uv レーン, Python 3.14） | ✅ [deep-research/](deep-research/README.md) |

> Deep Research は orchestrator-workers（動的計画＋並列実行）・parallelization（fan-out）・
> autonomous-agent（有界ループ＋ガードレール）・RAG（`Citation`／引用検証）・SSE（進捗イベント）の
> **既存プリミティブを合成**する（再実装しない）。参照アーキテクチャは Anthropic multi-agent research
> system / langchain open_deep_research / local-deep-research。契約（`ResearchBrief` / `SubQuestion` /
> `ResearchPlan` / `Finding` / `ResearchReport` / `ProgressEvent`）は他パターンと同じ
> [contracts/](contracts/README.md) に集約し（`Citation` は RAG 契約を再利用）、同一ドリフトテストで
> 正本一致を検知する。他フレームワーク（LangGraph / CrewAI / Microsoft Agent Framework / LlamaIndex /
> BeeAI / Langflow / Dify）との比較・ハイブリッド活用方針は
> [deep-research/COMPARISON.md](deep-research/COMPARISON.md)。

## 応用レイヤー（HITL 停止・承認・再開ハーネス）

RAG・SSE・Deep Research と同じく、**HITL（Human-in-the-Loop）もワークフローパターンではない**。
pydantic-ai v2 公式の **deferred-tools** 機構（`ApprovalRequired` → `DeferredToolRequests` →
`ToolApproved` / `ToolDenied`）で、リスクの高いアクションを人間の承認前で**停止**し、承認判断を
受けて**再開**する**承認フロー応用レイヤ**であり、ワークフロー6表とは別軸として索引する
（Spec 012）。

| 応用パターン | 構成 | レーン | 状態 |
|---|---|---|---|
| **HITL（停止・承認・再開）** | `output_type=[SupportOutput, DeferredToolRequests]` → 承認必須ツールでの停止 → `SessionStore` 保存 → 承認/拒否での再開 → 型安全な終端/再 defer 分岐 | `patterns/hitl/`（`frameworks/` 外の独立 uv レーン, Python 3.14） | ✅ [hitl/](hitl/README.md) |

> HITL は `sse/` と同格の独立レーン（Python 3.14、承認者はプロセス外の UI / オペレータ）。契約
> （`ActionType` / `ResolutionAction` / `SupportOutput`）は他パターンと同じ
> [contracts/](contracts/README.md) に集約し、同一ドリフトテストで正本一致を検知する。
> Durable Execution（公式統合先: Temporal / DBOS / Prefect — Restate は Restate 側 SDK）と
> セキュリティ（v1 併用時 `>=1.99.0` フロア、信頼できない `message_history` / URL の SSRF
> リスク、`safe_download` 経路）の設計ノートは正本 [hitl/README.md](hitl/README.md) を参照
> （実装は [013-agentic-ai-security](../specs/013-agentic-ai-security/) のスコープ）。

## 検証レーン（ハブの依存据え置きを外すための先行検証）

エージェントのパターンではなく、ハブ `vaz-agentic-ai-next/services/api` の依存を上げる前に、その変更を
本リポジトリで先に通しておくためのレーン。計画は
[`docs/slowapi-replacement-plan.md`](../docs/slowapi-replacement-plan.md)。

| 検証レーン | 構成 | レーン | 状態 |
|---|---|---|---|
| **レート制限（slowapi 置き換え）** | `limits` 直結の純 ASGI ミドルウェア（全ルート）＋ルート依存関数（厳しい上限）→ 単一の 429 実装 → Redis / メモリ縮退 | `patterns/rate-limit/`（`frameworks/` 外の独立 uv レーン, **Python 3.15**, fastapi / starlette 上限なし） | ✅ [rate-limit/](rate-limit/README.md) |

## 横断レイヤー（評価グレーダ / outcome+behavior 多軸採点）

RAG・SSE・Deep Research が個別の応用レイヤであるのに対し、**評価グレーダは
複数パターンに跨る横断契約**である。outcome（最終成果物）と behavior（過程・
振る舞い）を**分離**して多軸採点する共有契約 `GradeReport` を `patterns_contracts`
の単一実体として定義し、evaluator-optimizer / deep-research / autonomous-agent の
3 パターンが同一契約を参照する。ランタイム収束ゲートと eval グレーダの定義
ドリフトを 1 点で防ぐ（Spec 011）。

| 横断契約 | 構成 | レーン横断 | 状態 |
|---|---|---|---|
| **評価グレーダ（outcome+behavior 多軸採点）** | `Rating`（1–5 + `unknown`）→ `AxisScore`（criterion / rating / 非空 rationale）→ `GradeReport`（outcome/behavior 分離 + partial-credit `aggregate`）＋ `Judge[SubjectT]` 注入シーム | evaluator-optimizer / deep-research / autonomous-agent | ✅ [EVAL-GRADERS.md](EVAL-GRADERS.md) |

> 評価グレーダは個別パターン固有でない**真に横断的**な契約なので、6 パターン
> README とは別に横断 README [EVAL-GRADERS.md](EVAL-GRADERS.md) が正本を所有し、
> 同一ドリフトテスト（`patterns/contracts/tests/unit/test_contract_drift.py` の
> `_README_PATHS` に `eval-graders` を登録）で正本＝パッケージ実体の一致を検知する
> （ADR-1）。独立 judge による self-eval バイアス回避は実装規律（物理分離・別モデル
> 注入）で担保し、契約は採点結果のデータ形状＋`judge_id` 最小メタに留める（ADR-3）。
> `GradeReport` はオフライン/CI の多軸採点レイヤであり、各パターンのランタイム収束
> ゲート（`OptimizationResult` 等）を置換しない（後方互換 / ADR-4）。

## フレームワーク比較（本イテレーションで実測した差異）

| 比較軸 | PydanticAI (v2 Beta) | BeeAI Framework (0.1.x) | LlamaIndex Workflows (0.14.x) |
|---|---|---|---|
| 制御哲学 | Agent + 型付き出力の合成 | Pydantic state のステートマシン（戻り値で遷移） | 疎結合 step 間の非同期イベント発行/購読 |
| 構造化出力 | `output_type=Model`（検証失敗で自動リトライ） | `create_structure` + **明示再検証が必要** | `astructured_predict`（FC/テキスト補完に自動分岐） |
| 並列 fan-out | `asyncio.gather` | ステップ内 `asyncio.gather`（カーソルは単一） | `ctx.send_event` / `ctx.collect_events`（順序復元が必要） |
| オフラインテスト | TestModel / FunctionModel（公式・一級） | **公式モック無し** → ChatModel 継承フェイク自作（厳密ピン必須） | MockLLM は JSON 不可 → CustomLLM フェイク自作 |
| 可観測性 | `instrument_model`（gen_ai.* ネイティブ） | 依存可能な公式 OTel API 無し → 手動スパン | OpenInference Instrumentor（プロセスグローバル） |
| 型安全（pyright strict） | そのまま通る | ほぼ通る（ProviderName Literal 等は良質） | 上流スタブ不足で限定 ignore が必要 |

## レーン構成

各レーンは**独立 uv プロジェクト**（独自 lockfile / Python / ゲート）。
理由: `rate-limit` レーンが `>=3.15` で、他レーンの `>=3.14` と単一解決にすると全体が 3.15 に
寄るが、beeai レーンは 3.15 で入らない（litellm → `fastuuid` に cp315 wheel が無い）。
以前の beeai `<3.14` 上限は 2026-12-11 に解除済み（specs/005-cross-platform/research.md R-3 は当時の記録）。

- [frameworks/pydantic-ai/](frameworks/pydantic-ai/README.md) — Python 3.14
- [frameworks/beeai/](frameworks/beeai/README.md) — Python 3.14（3.15 は fastuuid の wheel 待ち）
- [frameworks/llamaindex/](frameworks/llamaindex/README.md) — Python 3.14

契約は依存ゼロの専用パッケージ [contracts/](contracts/README.md)
（shared-contracts、`requires-python >=3.14`）に集約され、各レーンは
`tool.uv.sources` のパス依存で import する（レーン内に複製を持たない）。
正本（各パターン README）とパッケージ実体の一致は、単一のドリフトテスト
`patterns/contracts/tests/unit/test_contract_drift.py` が検知する。

## 実行

```bash
mise run patterns:setup            # 3レーン同期（uv が各レーンの 3.14/3.15 を自動解決）
mise run patterns:check            # lint + format + typecheck + test（オフライン）
mise run patterns:audit            # レーン毎 pip-audit
mise run patterns:test:integration # 要ローカル Ollama（RUN_INTEGRATION_PATTERNS=1）
```

CI: `.github/workflows/patterns-ci.yml`（レーンマトリクス）/
`patterns-integration-ollama.yml`（週次 + paths PR）。

## ツール設計

[TOOL-DESIGN-NOTES.md](TOOL-DESIGN-NOTES.md) — Anthropic「Writing tools for agents」原則
（namespacing / token 効率 / `response_format` / 最小権限）の規約と準拠状況。実演は
[`tool_design.py`](frameworks/pydantic-ai/src/patterns_pydantic_ai/tool_design.py) /
解説 [`docs/tool-design.md`](../docs/tool-design.md)。

## セキュリティ

[SECURITY-NOTES.md](SECURITY-NOTES.md) — CVE 根拠・依存フロア・
OWASP Agentic AI Top 10 マッピング。
