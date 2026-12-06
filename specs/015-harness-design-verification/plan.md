# 015-harness-design-verification — Technical Plan

## Summary

`patterns/harness/` を `patterns/rate-limit/` と同型の depth-1 独立 `uv` 検証レーン（Python 3.14、パッケージ名 `patterns_harness`）として新設し、H-1（Cedar 引数レベル認可）、H-2（時間窓累積ガード）、H-3（MCP ツール定義ピン留め）、H-4（ハッシュ連鎖監査台帳＋PII マスキング＋実 PostgreSQL ロール権限検証）、H-5（`import-linter` 一方向 4 層契約）および R6（`docs/hub-intake-2026-12-harness.md` 取り込み記録）を検証する。ルート `pyproject.toml` や他レーン（`patterns/hitl/` 等）には依存やコード共有を持ち込まず（Constitution Principle IV / NFR-3）、`orchestration` → `adapters` → `guards` → `domain` の一方向 4 層を `import-linter`（`exhaustive = true`）で最初に固定した上で、各検証要素をその境界内で構築する。

## Architecture Overview

```mermaid
flowchart TD
  Caller["Caller / Test Driver"] --> Pipe["orchestration.pipeline (HarnessPipeline)"]
  Pipe --> Pin["guards.mcp_pin (McpPinVerifier)"]
  Pipe --> Cedar["adapters.cedar (CedarAuthorizer)"]
  Pipe --> Cum["guards.cumulative (CumulativeGuard)"]
  Pipe --> Appr["guards.approval (ApprovalGate)"]
  Pipe --> Ledger["adapters.postgres_ledger (PostgresAuditLedger)"]
  Cedar --> Files["adapters.files (Policy & Pin Loader)"]
  Pin --> Domain["domain (Models, Protocols, Errors)"]
  Cedar --> Domain
  Cum --> Domain
  Appr --> Domain
  Ledger --> Pii["guards.pii (PiiMasker)"]
  Ledger --> Chain["guards.ledger (Hash Chain & Verifier)"]
  Ledger --> Ckpt["adapters.checkpoint_store (FileCheckpointStore)"]
  Ledger --> Domain
  Ckpt --> Domain
  Files --> Domain
  Pii --> Domain
  Chain --> Domain
  Ledger -. "R4.2 live PG test only" .-> PG[("PostgreSQL (audit_ledger)")]
  Ckpt -. "independent of PG table" .-> CkptFile[("Checkpoint Anchor File")]
```

### 一方向 4 層アーキテクチャ（H-5: `import-linter` 強制）

`patterns_harness` は上位から下位への厳格な 4 層（`containers = ["patterns_harness"]`、`exhaustive = true`、`exclude_type_checking_imports = false`）で構成し、逆方向 import および未分類モジュールの追加を静的ゲートで禁止する:

1. **`orchestration`（最上位）**: 全防御コンポーネントを直列合成し、1 回のツール呼び出しに対する実行パイプラインを提供する。特に Gate 1（Cedar 認可）と Gate 2（`needsApproval` 承認ゲート）の独立並存（R1.4）を司る。
2. **`adapters`（外部境界層）**: `cedarpy`、`psycopg`、ローカルファイル（平文 `.cedar` / スキーマ / コミット済みピン JSON）といった外部 I/O・未型付けライブラリ境界を封じ込め、`domain` の厳格な Pydantic モデルと Protocol へ変換する。
3. **`guards`（純粋防御ロジック層）**: 時間窓累積ガード（`now` 注入・原子ロック）、MCP ツール定義正規化 SHA-256 照合、PII 二段マスキング/残留検知、ハッシュ連鎖算出/検証器、`needsApproval` 承認判定の純粋ロジックを保持する。外部 I/O・ネットワーク・システム時計に依存しない。
4. **`domain`（最下位）**: 全層が共有する Pydantic `BaseModel`、定数（`GENESIS_HASH`）、Protocol（`Clock` / `PolicyEvaluator` / `ApprovalPolicy` / `AuditLedgerStore` / `LedgerConnection`）、例外（`HarnessError` / `PiiLeakError`）のみを所有する。

`patterns_harness/__init__.py` は下位層からの再エクスポートを行わず空（docstring と `__all__ = []` のみ）に保ち、層境界を迂回する推移的 import を構造的に防ぐ。

### ツール実行パイプラインの制御フロー（独立 2 ゲート構造）

1. **MCP ピン検証（H-3）**: ツール定義（`name`, `description`, `inputSchema`）の正規化 SHA-256 をコミット済みピンと照合。未登録・不一致・非正規スキーマなら即座にブロック。
2. **Gate 1 — Cedar 引数レベル認可（H-1）**: 型付きスキーマ＋平文ポリシーで評価。`forbid` 一致、不正ポリシー/スキーマ、評価器例外はすべて fail-closed で DENY（人間承認の有無に関わらず即座に拒否）。
3. **Gate 2 — `needsApproval` 承認ゲート（R1.4）**: Cedar ALLOW 後、承認必須ツールで `human_approved=False` なら `pending_approval` で停止する。**この段階では累積ガードを消費しない**（承認待ち→承認後再開の 1 論理呼出で二重カウントされるのを防ぐ）。また Cedar DENY 時は本ゲートへ到達せず、人間承認で Cedar `forbid` を上書きする経路は存在しない。
4. **時間窓累積ガード（H-2）**: 最終実行直前（MCP ピン・Cedar・承認ゲートすべてを通過後）に、注入 `now` 時計と単一ロックで `(user_id, tool_name)` の窓内合計（`amount_minor`）・回数を原子検査＆記録する。超過時は履歴を変更せず拒否する。
5. **監査台帳追記（H-4）**: `actor_id`・`tool_name`・`decision`・`payload` の**全テキスト列**に対する PII 二段マスキング＋残留検査を通過したイベントのみ、ハッシュ連鎖付きで append-only 台帳へ追記する。

## Components

### 1. `DomainModels` (`patterns_harness.domain.models`, `patterns_harness.domain.protocols`)

- **Responsibility**: ハーネス全体で流通する厳格な Pydantic データモデル、境界 Protocol、定数、およびドメイン例外を単一定義する。
- **Public interface**:
  - Models & Types: `JsonScalar`, `JsonValue`, `ToolCallRequest`, `AuthzDecision`, `ApprovalGateResult`, `CumulativePolicy`, `CumulativeDecision`, `McpToolDefinition`, `PinVerificationResult`, `AuditLedgerInput`, `SanitizedAuditInput`, `AuditLedgerRow`, `LedgerCheckpoint`, `ChainVerificationResult`, `HarnessExecutionResult`
  - Protocols: `Clock` (`() -> datetime`), `PolicyEvaluator`, `ApprovalPolicy`, `AuditLedgerStore`, `CheckpointStore`, `LedgerConnection`, `LedgerCursor`
  - Errors & Constants: `HarnessError`, `PiiLeakError`, `CheckpointError`, `CheckpointRegressionError`, `GENESIS_HASH`
- **Owns**: 型定義・フィールドバリデーション（`extra="forbid"`, `bool` 混入/負値/非有限 `float`（NaN・Inf）/非 JSON 値/不正ハッシュ長拒否）・境界契約。
- **Does NOT own**: 評価ロジック、ファイル I/O、DB 接続、ロック制御、`cedarpy`/`psycopg` 依存。
- **Requirements**: 1.1, 1.2, 2.1, 2.2, 3.1, 4.1, 4.3, 5.1

### 2. `LayerBoundaryContract` (`patterns/harness/pyproject.toml`, `mise.toml`, `.github/workflows/patterns-ci.yml`)

- **Responsibility**: `patterns_harness` の 4 層一方向依存契約を `import-linter` で宣言し、ローカル集約ゲートと CI で機械強制する。
- **Public interface**: `[tool.importlinter]` 設定、`uv run lint-imports`（`mise run patterns:lint` / `mise run patterns:check` および `patterns-ci.yml` の `harness` ジョブから実行）。
- **Owns**: 層階層定義（`orchestration` → `adapters` → `guards` → `domain`）、`exhaustive = true` 強制、隔離された一時プロジェクトに対する逆方向 import 失敗証明テスト（`tests/unit/test_layer_contract.py`）。
- **Does NOT own**: 他レーン（`patterns/hitl/` 等）やルート `src/` の import 契約。
- **Requirements**: 5.1, 5.2, NFR-1, NFR-2, NFR-3

### 3. `CedarAuthorizer` (`patterns_harness.adapters.cedar`, `patterns_harness.adapters.files`, `patterns/harness/policies/`)

- **Responsibility**: `patterns/harness/policies/` 配下の平文ポリシーと型付きスキーマを読み込み、`cedarpy` で引数レベル認可を評価して fail-closed の `AuthzDecision` を返す。
- **Public interface**:
  - `load_text_policies(directory: Path) -> str`
  - `load_schema_text(path: Path) -> str`
  - `CedarAuthorizer(policies: str, schema: str, *, evaluator: Callable[..., Any] | None = None)`
  - `CedarAuthorizer.authorize(request: ToolCallRequest) -> AuthzDecision`
- **Owns**: `cedarpy` 呼び出しの隔離、エンティティ/コンテキスト変換、`forbid` 決定と `diagnostics.reasons` の記録、構文/スキーマエラー・`NoDecision`・例外送出時の fail-closed 変換。
- **Does NOT own**: 人間承認フロー（`needsApproval`）、累積制限、監査台帳への永続化。
- **Requirements**: 1.1, 1.2, 1.3, 1.4

### 4. `ApprovalGate` (`patterns_harness.guards.approval`)

- **Responsibility**: ツール名または引数条件に基づく `needsApproval` 相当の承認要否判定を Cedar 認可から独立して提供する。
- **Public interface**:
  - `ApprovalGate(always_require: frozenset[str], amount_threshold_minor: int | None = None)`
  - `ApprovalGate.evaluate(request: ToolCallRequest, *, approved: bool = False) -> ApprovalGateResult`
- **Owns**: 承認要否（`needs_approval`）と承認済みフラグに応じた `approved` / `pending_approval` 判定（金額閾値は `ToolCallRequest.amount_minor` と同一の整数 minor unit を使用）。
- **Does NOT own**: Cedar ポリシー評価（`forbid` の上書き不可）、累積予算の消費、セッション永続化、HTTP エンドポイント、DBOS/Inngest 耐久実行。
- **Requirements**: 1.4

### 5. `CumulativeGuard` (`patterns_harness.guards.cumulative`)

- **Responsibility**: 注入された `now` 時計と単一ロックを用いて、同一ユーザ×同一ツールの時間窓内合計（`amount_minor`）・回数を原子的に検査・記録し、split-to-evade を遮断する。
- **Public interface**:
  - `CumulativeGuard(policies: Mapping[str, CumulativePolicy], *, now: Clock, before_record_hook: Callable[[], None] | None = None)`
  - `CumulativeGuard.check_and_record(user_id: str, tool_name: str, amount_minor: int) -> CumulativeDecision`
  - `CumulativeGuard.check_and_record_async(user_id: str, tool_name: str, amount_minor: int) -> CumulativeDecision`（R2.3 の非同期並行レース不在証明用）
- **Owns**: 窓内履歴のメモリ保持、窓外剪定、整数 `sum`/`count` 上限判定、チェック〜書込の単一ロック原子性。
- **Does NOT own**: システム時計の参照（全面禁止）、分散ストア（Redis/PostgreSQL）永続化、Cedar 認可。
- **Requirements**: 2.1, 2.2, 2.3, NFR-2

### 6. `McpPinVerifier` (`patterns_harness.guards.mcp_pin`, `patterns_harness.adapters.files`, `patterns/harness/pins/mcp_tools.json`)

- **Responsibility**: MCP ツール定義（`name`, `description`, `inputSchema`）の正規化 JSON SHA-256 を算出し、コミット済みピンとの一致を検証して未登録・改変（rug-pull）をブロックする。
- **Public interface**:
  - `compute_tool_pin(tool: McpToolDefinition) -> str`
  - `load_pinned_hashes(path: Path) -> Mapping[str, str]`
  - `McpPinVerifier(pinned_hashes: Mapping[str, str])`
  - `McpPinVerifier.verify(tool: McpToolDefinition) -> PinVerificationResult`
- **Owns**: 正規化シリアライズ規則、SHA-256 ハッシュ計算、定数時間照合、未登録/不一致/不正ピン形式の拒否。
- **Does NOT own**: MCP サーバとのネットワーク通信、ツールの実実行、ピンファイルの自動書き換え。
- **Requirements**: 3.1, 3.2, NFR-2

### 7. `PiiMasker` (`patterns_harness.guards.pii`)

- **Responsibility**: 監査イベントの**全テキスト列**（`actor_id`・`tool_name`・`decision` および `payload` 内の全キー/値/配列要素）に含まれる生 PII パターンを再帰的にマスキングし、マスキング後に生パターンが 1 件でも残留していれば fail-closed で `PiiLeakError` を送出する。
- **Public interface**:
  - `PiiMasker(*, patterns: Mapping[str, re.Pattern[str]] | None = None, sanitizer: Callable[[str], str] | None = None)`
  - `PiiMasker.mask_and_verify(text: str) -> str`（生パターン残留時に `PiiLeakError` を送出）
  - `PiiMasker.sanitize_audit_input(event: AuditLedgerInput) -> SanitizedAuditInput`（全列＋再帰的 `payload` のマスキング、正規化 JSON 化、および行全体の最終残留検査を単一経路で強制）
  - `PiiMasker.find_raw_pii(text: str) -> tuple[str, ...]`
- **Owns**: PII 正規表現セット（email / phone / credit_card / bearer_token / national_id）、置換タグ生成、`mask` 後の独立再スキャンと全列 fail-closed 拒否。
- **Does NOT own**: データベース書込、ハッシュ計算、復号/逆変換（不可逆マスキング）。
- **Requirements**: 4.3

### 8. `HashChainLedger` (`patterns_harness.guards.ledger`, `patterns_harness.adapters.checkpoint_store`, `patterns_harness.adapters.postgres_ledger`)

- **Responsibility**: 各行に `prev_hash` と `row_hash` を持つ append-only 監査台帳のハッシュ計算・改ざん検証器、台帳削除権限から独立した `CheckpointStore` 永続アンカー、および安全な識別子合成と権限分離を備えた PostgreSQL アダプタを提供する。
- **Public interface**:
  - Pure (`guards.ledger`):
    - `compute_row_hash(*, seq: int, occurred_at: datetime, actor_id: str, tool_name: str, decision: str, payload_json: str, prev_hash: str) -> str`
    - `verify_chain(rows: Sequence[AuditLedgerRow], *, expected_checkpoint: LedgerCheckpoint | None) -> ChainVerificationResult`（`expected_checkpoint` は必須キーワード引数。非空台帳で `None` の場合は `checkpoint_missing` で fail-closed とし、末尾削除・全削除・head 不一致も検知する）
  - Checkpoint Anchor (`adapters.checkpoint_store`):
    - `FileCheckpointStore(path: Path)`（`CheckpointStore` 実装。PostgreSQL 台帳の削除境界とは独立したファイルへ `LedgerCheckpoint` をプロセス間排他ロック下で原子的に書込・読出する）
    - `FileCheckpointStore.save(checkpoint: LedgerCheckpoint) -> None`（専用ロックファイル `<path>.lock` に対する `fcntl.flock(LOCK_EX)` の単一クリティカルセクション内で「既存 checkpoint 読出 → 単調増加検証（`existing.last_seq > checkpoint.last_seq` または同一 `last_seq` で異なる `head_hash` を `CheckpointRegressionError` で拒否）→ 同ディレクトリ一時ファイル書込＋`os.fsync` → `os.replace` → 親ディレクトリ `os.fsync`」を完結させ、複数インスタンス・プロセス間の stale-writer 後退を防ぐ）
    - `FileCheckpointStore.load() -> LedgerCheckpoint | None`（`<path>.lock` の共有ロック `LOCK_SH` 下で読出。ファイル未作成時のみ `None`。破損・不正 JSON・スキーマ違反・読取不能時は `CheckpointError` を送出し fail-closed とする）
  - Adapter (`adapters.postgres_ledger`):
    - `validate_sql_identifier(name: str, *, max_length: int = 63) -> str`（`^[a-z_][a-z0-9_]*$` かつ長さ `<= max_length` 厳格検証；`table_name` は `<table_name>_seq_seq` が PostgreSQL `NAMEDATALEN` 63 バイト以内に収まるよう `max_length=55` を適用し、導出 sequence 名も `max_length=63` で検証する）
    - `provision_audit_ledger(admin_conn: LedgerConnection, *, app_role: str, table_name: str = "audit_ledger") -> None`（全 DDL 識別子を `validate_sql_identifier` + `psycopg.sql.Identifier` で安全合成）
    - `PostgresAuditLedger(conn: LedgerConnection, *, pii_masker: PiiMasker, checkpoint_store: CheckpointStore, table_name: str = "audit_ledger")`（`checkpoint_store` 必須注入）
    - `PostgresAuditLedger.append(event: AuditLedgerInput) -> AuditLedgerRow`（DB `COMMIT` 直後に `checkpoint_store.save(LedgerCheckpoint(last_seq=row.seq, head_hash=row.row_hash))` を実行）
    - `PostgresAuditLedger.fetch_all() -> list[AuditLedgerRow]`
    - `PostgresAuditLedger.verify() -> ChainVerificationResult`（`fetch_all()` と `checkpoint_store.load()` を必須実行し、`CheckpointError` 時は `checkpoint_unavailable` で fail-closed 返却、通常時は `verify_chain(rows, expected_checkpoint=checkpoint)` へ委譲する）
- **Owns**: ハッシュ連鎖計算規則、改変/中間削除/末尾削除（独立 `CheckpointStore` 必須照合）/並替検知、追記前の `PiiMasker.sanitize_audit_input` 適用（全列対象・残留時は DB 書込前に fail-closed）、排他ロック下の直列追記、SQL 識別子検証（table 最大 55 文字・sequence 最大 63 文字）+ `psycopg.sql.Identifier` による `INSERT, SELECT` 限定 DDL 構築。
- **Does NOT own**: ハブ本番 DB への書込（R4.4: ハブの TypeScript single-writer 則を変更しない）、MinIO/WORM アーカイブ等の本番クラウドインフラ（Out of Scope）、DB マイグレーションツール導入。
- **Requirements**: 4.1, 4.2, 4.3, 4.4, NFR-2

### 9. `HarnessPipeline` (`patterns_harness.orchestration.pipeline`)

- **Responsibility**: MCP ピン検証 → Cedar 認可（Gate 1）→ `needsApproval` 承認ゲート（Gate 2）→ 累積ガード → 監査台帳追記を合成し、2 つの独立ゲートが互いを代替せずに並存すること、および承認待ち→再開で累積予算を二重消費しないことを実証する。
- **Public interface**:
  - `HarnessPipeline(*, pin_verifier: McpPinVerifier, authorizer: PolicyEvaluator, cumulative_guard: CumulativeGuard, approval_gate: ApprovalPolicy, ledger: AuditLedgerStore, now: Clock)`
  - `HarnessPipeline.evaluate(tool: McpToolDefinition, request: ToolCallRequest, *, human_approved: bool = False) -> HarnessExecutionResult`
- **Owns**: 評価順序の不変条件（ピン不一致・Cedar DENY 時は承認ゲートをスキップし人間承認でのバイパスを許さない；`pending_approval` 停止時は累積枠を消費せず、最終許可時のみ 1 回記録する）、各判定結果の統合と監査イベント記録。
- **Does NOT own**: LLM 推論呼び出し、HTTP サーバ公開、DBOS/Inngest 耐久オーケストレーション。
- **Requirements**: 1.1, 1.2, 1.3, 1.4, 2.1, 2.2, 3.1, 4.1, 4.3

### 10. `IntakeEvidenceLedger` (`docs/hub-intake-2026-12-harness.md`, `docs/README.md`)

- **Responsibility**: H-1〜H-5 の検証結果（解決版、install script 判断、コマンドと結果、閉じるギャップ、照合したハブ側制約と解除可否）を `docs/hub-intake-2026-10.md` 形式で記録する。
- **Public interface**: Markdown 検証記録文書および `docs/README.md` 索引リンク。
- **Owns**: ハブ `docs/dependency-policy.md` §8.2（1 項目 1 PR、検証記録リンク付き、設定コピー禁止）向けの根拠整理と制約照合表。
- **Does NOT own**: ハブ側リポジトリへのファイルコピーや PR 作成。
- **Requirements**: 6.1, 6.2, NFR-1

## Data Model

```mermaid
erDiagram
  TOOL_CALL_REQUEST ||--|| AUTHZ_DECISION : "evaluated by Cedar"
  TOOL_CALL_REQUEST ||--|| CUMULATIVE_DECISION : "checked by window guard"
  TOOL_CALL_REQUEST ||--|| APPROVAL_GATE_RESULT : "checked by needsApproval"
  MCP_TOOL_DEFINITION ||--|| PIN_VERIFICATION_RESULT : "verified against pin"
  HARNESS_EXECUTION_RESULT ||--|| AUDIT_LEDGER_ROW : "appended to"
  AUDIT_LEDGER_ROW ||--o| AUDIT_LEDGER_ROW : "prev_hash chains to row_hash"
```

### ドメイン Pydantic モデル（`patterns_harness.domain.models`）

全モデルは `ConfigDict(frozen=True, extra="forbid")` とし、未定義フィールドの混入を境界で拒否する。

| Entity | Field | Type | Notes |
|---|---|---|---|
| `ToolCallRequest` | `user_id` | `str` | 呼び出し主体（空文字禁止） |
| `ToolCallRequest` | `user_role` | `str` | Cedar principal 属性（例: `"support"`, `"admin"`） |
| `ToolCallRequest` | `tool_name` | `str` | ツール識別子（空文字禁止） |
| `ToolCallRequest` | `resource_id` | `str` | 対象リソース（例: customer ID / account ID） |
| `ToolCallRequest` | `amount_minor` | `StrictInt` (`int`) | 累積・Cedar・承認の全層共通の整数 minor unit（例: USD セント、`>= 0`、`bool`/`float` 拒否） |
| `ToolCallRequest` | `arguments` | `dict[str, str \| StrictInt \| bool]` | ツール引数の型付きスカラー写像（Cedar context へ展開、浮動小数点なし） |
| `AuthzDecision` | `allowed` | `bool` | `Decision.Allow` かつエラー 0 件のときのみ `True` |
| `AuthzDecision` | `decision` | `Literal["allow", "deny"]` | 最終認可結果 |
| `AuthzDecision` | `reasons` | `tuple[str, ...]` | 発火ポリシー ID・DENY 理由（R1.2） |
| `AuthzDecision` | `errors` | `tuple[str, ...]` | `cedarpy` 診断エラー |
| `AuthzDecision` | `fail_closed_reason` | `str \| None` | 例外・不正スキーマ/ポリシー時の強制拒否理由（R1.3） |
| `ApprovalGateResult` | `needs_approval` | `bool` | ツールが人間承認を要するか |
| `ApprovalGateResult` | `status` | `Literal["approved", "pending_approval", "not_required"]` | 承認ゲートの独立判定（R1.4） |
| `CumulativePolicy` | `window_seconds` | `float` | 時間窓幅（有限値 `> 0`） |
| `CumulativePolicy` | `max_sum_minor` | `StrictInt \| None` | 窓内累積合計上限（整数 minor unit、`>= 0`、`max_sum_minor` と `max_count` の少なくとも一方は非 `None`） |
| `CumulativePolicy` | `max_count` | `StrictInt \| None` | 窓内累積回数上限（`>= 1`） |
| `CumulativeDecision` | `allowed` | `bool` | 許可時のみ履歴に記録 |
| `CumulativeDecision` | `window_sum_minor` | `int` | 判定後（許可時は加算後、拒否時は加算前）の窓内合計（整数 minor unit） |
| `CumulativeDecision` | `window_count` | `int` | 判定後の窓内回数 |
| `CumulativeDecision` | `reason` | `str \| None` | 拒否時の超過要因（`sum_limit_exceeded` / `count_limit_exceeded`） |
| `McpToolDefinition` | `name` | `str` | MCP ツール名（空文字禁止） |
| `McpToolDefinition` | `description` | `str` | モデル向け説明文 |
| `McpToolDefinition` | `input_schema` | `dict[str, JsonValue]` | JSON エイリアス `inputSchema`（`populate_by_name=True`、再帰的 `JsonValue` で非有限 `float`・非 JSON 値を境界拒否） |
| `PinVerificationResult` | `allowed` | `bool` | ピン一致時のみ `True` |
| `PinVerificationResult` | `tool_name` | `str` | 対象ツール名 |
| `PinVerificationResult` | `actual_hash` | `str` | 正規化 JSON の SHA-256（64 桁小文字 hex） |
| `PinVerificationResult` | `expected_hash` | `str \| None` | コミット済みピン値（未登録時は `None`） |
| `PinVerificationResult` | `reason` | `Literal["matched", "unpinned", "hash_mismatch", "invalid_pin"]` | 判定理由（R3.1 / R3.2） |
| `AuditLedgerInput` | `occurred_at` | `datetime` | UTC aware 必須 |
| `AuditLedgerInput` | `actor_id` | `str` | 実行主体 ID（追記前に `PiiMasker` 対象） |
| `AuditLedgerInput` | `tool_name` | `str` | 対象ツール名（追記前に `PiiMasker` 対象） |
| `AuditLedgerInput` | `decision` | `str` | パイプライン判定結果（追記前に `PiiMasker` 対象） |
| `AuditLedgerInput` | `payload` | `dict[str, JsonValue]` | 追記前に `PiiMasker` へ通す型付き JSON ペイロード（非有限 `float`・非 JSON 値拒否） |
| `SanitizedAuditInput` | `occurred_at` | `datetime` | UTC aware |
| `SanitizedAuditInput` | `actor_id` | `str` | マスキング＆残留検証済み主体 ID |
| `SanitizedAuditInput` | `tool_name` | `str` | マスキング＆残留検証済みツール名 |
| `SanitizedAuditInput` | `decision` | `str` | マスキング＆残留検証済み判定結果 |
| `SanitizedAuditInput` | `payload_json` | `str` | マスキング＆残留検証済み正規化 JSON 文字列 |
| `AuditLedgerRow` | `seq` | `int` | `>= 1` の厳密単調増加 ID（`BIGSERIAL PRIMARY KEY`。ロールバック起因の正常欠番を許容する） |
| `AuditLedgerRow` | `occurred_at` | `datetime` | UTC タイムスタンプ（`TIMESTAMPTZ NOT NULL`） |
| `AuditLedgerRow` | `actor_id` | `str` | マスキング済み主体 ID |
| `AuditLedgerRow` | `tool_name` | `str` | ツール名 |
| `AuditLedgerRow` | `decision` | `str` | 判定結果 |
| `AuditLedgerRow` | `payload_json` | `str` | PII マスキング＆検証済みの正規化 JSON 文字列 |
| `AuditLedgerRow` | `prev_hash` | `str` | 直前行の `row_hash`（先頭行は `GENESIS_HASH` = `"0" * 64`） |
| `AuditLedgerRow` | `row_hash` | `str` | 本行の SHA-256（64 桁小文字 hex） |
| `LedgerCheckpoint` | `last_seq` | `int` | 期待される最新連番（`>= 0`、末尾行削除の外部アンカー検証用） |
| `LedgerCheckpoint` | `head_hash` | `str` | 期待される最新 `row_hash`（空台帳時は `GENESIS_HASH`） |
| `ChainVerificationResult` | `valid` | `bool` | 全行整合（＋指定時は `expected_checkpoint` 一致）時のみ `True` |
| `ChainVerificationResult` | `checked_rows` | `int` | 検証済み行数 |
| `ChainVerificationResult` | `failure_seq` | `int \| None` | 最初に不整合を検出した `seq`（末尾欠落時は期待 `last_seq`） |
| `ChainVerificationResult` | `failure_reason` | `str \| None` | `genesis_mismatch` / `sequence_order_invalid` / `prev_hash_mismatch` / `row_hash_mismatch` / `tail_truncated_or_head_mismatch` / `checkpoint_missing` / `checkpoint_unavailable` |
| `HarnessExecutionResult` | `outcome` | `Literal["allowed", "denied", "pending_approval"]` | パイプライン最終結果 |
| `HarnessExecutionResult` | `blocked_by` | `Literal["mcp_pin", "cedar", "cumulative_guard", "approval_gate"] \| None` | 停止・拒否した層 |
| `HarnessExecutionResult` | `pin_result` | `PinVerificationResult` | H-3 判定結果 |
| `HarnessExecutionResult` | `authz_decision` | `AuthzDecision \| None` | H-1 判定結果（ピン不一致時は未評価 `None`） |
| `HarnessExecutionResult` | `cumulative_decision` | `CumulativeDecision \| None` | H-2 判定結果 |
| `HarnessExecutionResult` | `approval_result` | `ApprovalGateResult \| None` | R1.4 承認ゲート結果 |
| `HarnessExecutionResult` | `audit_row` | `AuditLedgerRow \| None` | H-4 追記済み監査行 |

### PostgreSQL テーブル定義（`audit_ledger`）

- カラム: `seq BIGSERIAL PRIMARY KEY`, `occurred_at TIMESTAMPTZ NOT NULL`, `actor_id TEXT NOT NULL`, `tool_name TEXT NOT NULL`, `decision TEXT NOT NULL`, `payload_json TEXT NOT NULL`, `prev_hash CHAR(64) NOT NULL`, `row_hash CHAR(64) NOT NULL`
- 制約: `UNIQUE (prev_hash)`（単一チェーン分岐防止）
- 権限分離（R4.2）および安全な DDL 合成:
  - `table_name` は `validate_sql_identifier(table_name, max_length=55)`（導出 `<table_name>_seq_seq` が PostgreSQL 63 バイト上限に必ず収まる範囲）、`app_role` および導出 sequence 名は `validate_sql_identifier(..., max_length=63)` で検証した上で、全 DDL/DML の識別子を `psycopg.sql.SQL(...).format(table=sql.Identifier(...), role=sql.Identifier(...), seq=sql.Identifier(...))` で組み立てる（文字列補間・f-string SQL は禁止）。
  - `PUBLIC` からテーブル権限をすべて `REVOKE`。
  - アプリロール（`NOSUPERUSER NOCREATEDB NOCREATEROLE`）へ `INSERT, SELECT ON TABLE <table_name>` と `USAGE, SELECT ON SEQUENCE <table_name>_seq_seq` のみを `GRANT`。
  - `UPDATE`, `DELETE`, `TRUNCATE` は付与せず明示的に `REVOKE` し、アプリロールからの実行が `psycopg.errors.InsufficientPrivilege` で拒否されることを実 PostgreSQL で検証する。

## Interfaces / Contracts

### 1. H-5 `import-linter` 層契約（`patterns/harness/pyproject.toml`）

```toml
[tool.importlinter]
root_package = "patterns_harness"
exclude_type_checking_imports = false

[[tool.importlinter.contracts]]
name = "One-way harness layer hierarchy"
type = "layers"
containers = ["patterns_harness"]
layers = [
    "orchestration",
    "adapters",
    "guards",
    "domain",
]
exhaustive = true
```

- 実行経路:
  - ローカル集約ゲート: `mise run patterns:check` → `mise run patterns:lint` 内で `(cd patterns/harness && uv run ruff check . && uv run lint-imports)` を実行。
  - CI: `.github/workflows/patterns-ci.yml` の `harness` ジョブで `uv run lint-imports` を独立ステップとして実行。
- 逆方向 import 失敗証明テスト（R5.2、`tests/unit/test_layer_contract.py`）の隔離プロトコル:
  - `patterns/harness/pyproject.toml` と `patterns/harness/src/patterns_harness/` の両方を `tmp_path` 配下の一時プロジェクトへ複製し、元のソースツリーは一切変更しない。
  - `subprocess.run([str(Path(sys.executable).parent / "lint-imports"), "--config", str(tmp_project / "pyproject.toml")], cwd=tmp_project, env={..., "PYTHONPATH": str(tmp_project / "src")})` で `mise` / CI と同一の `lint-imports` console script を直接起動し、`.venv` の editable インストールより `tmp_project/src` が優先されることを明示確認する。
  - クリーン複製で exit 0 であることを確認後、`tmp_project/src/patterns_harness/domain/` に上位層（`patterns_harness.orchestration`）への逆方向 import を注入し、非ゼロ終了コードに加えて出力に契約名 `"One-way harness layer hierarchy"` および違反元・違反先モジュール名が含まれることを検証する。

### 2. H-1 Cedar ポリシー & スキーマ契約（`patterns/harness/policies/`）

- ポリシーファイル: `patterns/harness/policies/tool_access.cedar`（平文テキスト、複数ポリシーに `@id("...")` アノテーションを付与して `diagnostics.reasons` で DENY 理由を特定可能にする）。
  - 例示ルール構造（全層共通の整数 minor unit `amount_minor` を使用、USD セント換算）:
    - `permit`: `Harness::User` が `Harness::Action::"invoke_tool"` を `Harness::Tool` に対して実行することを基本許可（例: `context.amount_minor <= 100000`［\$1,000.00］かつ通常ロール）。
    - `forbid`: 禁止条件（例: `context.recipient_in_allowlist == false`、または高額/禁止ツール `resource == Harness::Tool::"wire_transfer"` かつ `context.amount_minor > 50000`［\$500.00］）に一致した場合は無条件 DENY。
- 型付きスキーマ: `patterns/harness/policies/schema.cedarschema.json`（namespace `Harness`、entity `User` / `Tool`、action `invoke_tool` と型付き `context` 属性 `amount_minor: Long`・`recipient_in_allowlist: Boolean`・`user_role: String`）。
  - Cedar・累積ガード・承認ゲートすべてが `amount_minor: int`（整数 minor unit、`bool`/`float` 拒否）を共有するため、単位不整合や丸め誤差が構造的に発生しない。

### 3. H-3 MCP ピンファイル契約（`patterns/harness/pins/mcp_tools.json`）

- JSON オブジェクト形式: `{ "<tool_name>": "<64-char lowercase sha256 hex>" }`。
- 正規化・決定論契約:
  - `McpToolDefinition.input_schema` は再帰的 `JsonValue` として境界検証し、非有限 `float`（`NaN` / `±Inf`）や非 JSON オブジェクトを fail-closed で拒否する。
  - 整数値の `float`（例: `1.0`）は整数 `1` へ正規化（`-0.0` は `0` へ正規化）し、全文字列・オブジェクトキーは Unicode NFC 正規化を適用する。
  - 正規化入力 `{"description": ..., "inputSchema": ..., "name": ...}` を `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)` で UTF-8 バイト列化し SHA-256 算出する。

### 4. H-4 監査台帳ハッシュ正規化 & 統合テスト環境変数契約

- `row_hash` 正規化入力: `PiiMasker.sanitize_audit_input` 適用後の `{"actor_id": ..., "decision": ..., "occurred_at": occurred_at.astimezone(UTC).isoformat(timespec="microseconds"), "payload_json": ..., "prev_hash": ..., "seq": seq, "tool_name": ...}` の `sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False` UTF-8 バイト列の SHA-256。
- 統合テスト環境変数・CI 実行分離契約:
  - `HARNESS_PG_URL`: 実 PostgreSQL 接続 URI（例: `postgresql://postgres:postgres@localhost:5432/harness_test`）。未設定時は `tests/integration/test_postgres_ledger.py` を skip。
  - `EXPECT_LIVE_TESTS`: `patterns_contracts.pytest_live_guard` は対象 pytest セッション内の全 `call` 件数を合算するため、ユニットテスト混在実行では統合テスト全 skip を見逃す偽成功が起き得る。したがって CI（`.github/workflows/patterns-ci.yml` の `harness` ジョブ）およびローカルは実行ステップを厳格分離する:
    1. **オフラインユニット + カバレッジステップ**: `uv run pytest tests/unit --cov --cov-report=term`（`EXPECT_LIVE_TESTS` 未設定・ネットワーク遮断下で 98% 下限を検証）
    2. **実 PostgreSQL 統合ステップ**: `HARNESS_PG_URL=... EXPECT_LIVE_TESTS=7 uv run pytest tests/integration`（`tests/integration` のみを対象とすることで、ライブテスト 7 件［`append+verify` 正常系、`nextval` ロールバック欠番後の `append+verify` 正常系、アプリロール `UPDATE` / `DELETE` / `TRUNCATE` 拒否、改ざん/中間削除/並替検知、別接続の新規 `PostgresAuditLedger.verify()` による末尾削除検知］が 1 件でも skip されたら確実に赤にする）
    - ローカル `mise run patterns:test:integration:harness` も同一の `cd patterns/harness && HARNESS_PG_URL=... EXPECT_LIVE_TESTS=7 uv run pytest tests/integration` を実行する。
- CI サービスコンテナ（`.github/workflows/patterns-ci.yml` `harness` ジョブ）:
  - `postgres:17-alpine`（`POSTGRES_USER=postgres`, `POSTGRES_PASSWORD=postgres`, `POSTGRES_DB=harness_test`, port `5432:5432`, healthcheck `pg_isready -U postgres -d harness_test`）。
  - 全 `uses:` 行は 40 桁 SHA + `# vX.Y.Z` コメント（`tests/unit/test_ci_workflows.py` 準拠）。

### 5. R6 取り込み記録契約（`docs/hub-intake-2026-12-harness.md`）

- `docs/hub-intake-2026-10.md` フォーマット準拠:
  - 冒頭メタデータ（作成日・宛先 `vaz-agentic-ai-next`・取り込み手順 `docs/dependency-policy.md` §8.2）
  - §1 Evidence ledger（正規化表: `ID` / `項目` / `status` / `根拠・次の条件`）
  - §2〜§6 H-1〜H-5 各項目の検証記録（resolved versions、実行コマンドと結果、閉じるギャップ、照合したハブ側制約［single-writer 則、`RECIPIENT_ALLOWLIST`、ADR-0001、ADR-0011 等］と解除可否、1 項目 1 PR チェックリスト）
  - §7 依存監査・ガバナンスサマリ（NFR-1 + 憲法依存規約: 全新規依存の `uv.lock` 版、wheel/install script 判断、`pip-audit` 結果、および撤退条件）

### 6. Dependency Governance（新規依存の採用理由・撤退条件）

憲法 Additional Constraints「新しい runtime dependency は、既存 library で解けない gap、採用理由、影響する lane、撤退条件を記録する」に従い、以下に定める（`docs/hub-intake-2026-12-harness.md` §7 にも転記する）:

| Dependency | 区分 | 既存 library で解けない gap・採用理由 | 影響する lane | 代替案・撤退条件（撤退判断者: 承認者 `Fukuchan77`） |
|---|---|---|---|---|
| `cedarpy` | runtime | R1.1 が指定する Cedar ポリシー（型付きスキーマ＋`forbid` 優先）評価エンジンは標準ライブラリや既存依存に存在しない。Rust Cedar 本体直結の wheel で決定論評価可能 | `patterns/harness` のみ（ルートおよび他レーン無影響） | 代替: OPA/Rego（`regopy` / sidecar）または TypeScript 側 `@cedar-policy/cedar-wasm`。**撤退条件**: (1) Python 3.14 向けバイナリ wheel が解決できない・sdist ビルドが必須化、(2) 未修正 HIGH/CRITICAL CVE が `pip-audit` で露出し 30 日以内に修正版が出ない、(3) 型付きスキーマ評価 API が fail-closed 要件を満たさない、のいずれかに該当した場合は H-1 を `rejected` として記録し撤退する |
| `psycopg[binary]` | runtime | R4.2 が要求する実 PostgreSQL への接続・`REVOKE`/`GRANT` 権限分離検証・`InsufficientPrivilege` 捕捉は標準ライブラリでは不可。3.3+ が Python 3.14 公式対応・`libpq` 同梱 wheel・`py.typed` 完備 | `patterns/harness` のみ（ルートおよび他レーン無影響） | 代替: `asyncpg` または pure-Python `psycopg`（システム `libpq` 併用）。**撤退条件**: (1) 対象 Python 版向け `psycopg-binary` wheel 欠如または `libpq` 由来 HIGH/CRITICAL CVE が未修正のまま残留、(2) R4.4 の判断でハブが TypeScript 側（Drizzle/pg）のみで監査台帳を検証・採用し Python 側 PG 検証が不要になった場合、レーンごと退役させる |
| `import-linter` | dev | R5.1 が指定する Python モジュール間の一方向層依存契約（`layers`, `exhaustive = true`）を Ruff 単体では強制できない | `patterns/harness` のみ（dev 依存限定） | 代替: `tach` または AST ベースの自前 import 検証ユニットテスト。**撤退条件**: Python 3.14+ 構文パース不能または未修正 CVE 発生時は AST ガードテストへ移行する |

## File Structure Plan

| File | Create/Modify | Responsibility |
|---|---|---|
| `patterns/harness/.python-version` | Create | `patterns/harness` レーンの Python シリーズピン（`3.14`）を宣言する |
| `patterns/harness/pyproject.toml` | Create | 独立 `uv` プロジェクト設定（依存・ruff・pyright strict・pytest・coverage 98%・`[tool.importlinter]` 4 層契約）を定義する |
| `patterns/harness/uv.lock` | Create | `patterns/harness` の確定依存ロックファイルを保持する |
| `patterns/harness/README.md` | Create | 検証レーンの目的、4 層構造、オフライン/実 PostgreSQL 実行手順を文書化する |
| `patterns/harness/policies/tool_access.cedar` | Create | H-1 検証用の平文 Cedar `permit`/`forbid` ポリシーを定義する |
| `patterns/harness/policies/schema.cedarschema.json` | Create | H-1 検証用の型付き Cedar JSON スキーマを定義する |
| `patterns/harness/pins/mcp_tools.json` | Create | H-3 検証用のコミット済み MCP ツール定義 SHA-256 ピンを保持する |
| `patterns/harness/src/patterns_harness/__init__.py` | Create | 空のパッケージルート（`__all__ = []`）として層間迂回 import を防止する |
| `patterns/harness/src/patterns_harness/py.typed` | Create | PEP 561 型情報配布マーカーを宣言する |
| `patterns/harness/src/patterns_harness/domain/__init__.py` | Create | `domain` 層の公開モデル・Protocol・例外を再エクスポートする |
| `patterns/harness/src/patterns_harness/domain/models.py` | Create | 全層共通の厳格 Pydantic モデル群と `GENESIS_HASH` 定数を定義する |
| `patterns/harness/src/patterns_harness/domain/protocols.py` | Create | 層間境界 Protocol（`Clock`, `PolicyEvaluator`, `ApprovalPolicy`, `AuditLedgerStore`, `LedgerConnection`, `LedgerCursor`）と例外を定義する |
| `patterns/harness/src/patterns_harness/guards/__init__.py` | Create | `guards` 層の公開ガード・検証器を再エクスポートする |
| `patterns/harness/src/patterns_harness/guards/approval.py` | Create | R1.4 検証用の独立した `needsApproval` 相当承認ゲートを提供する |
| `patterns/harness/src/patterns_harness/guards/cumulative.py` | Create | H-2 の `now` 注入・単一ロック原子チェック＆記録による時間窓累積ガードを提供する |
| `patterns/harness/src/patterns_harness/guards/mcp_pin.py` | Create | H-3 の MCP ツール定義正規化 SHA-256 算出と定数時間ピン照合を提供する |
| `patterns/harness/src/patterns_harness/guards/pii.py` | Create | H-4 (R4.3) の二段 PII マスキングと生パターン残留時の fail-closed 検査を提供する |
| `patterns/harness/src/patterns_harness/guards/ledger.py` | Create | H-4 (R4.1) の行ハッシュ算出と改変/削除/並替を検知するハッシュ連鎖検証器を提供する |
| `patterns/harness/src/patterns_harness/adapters/__init__.py` | Create | `adapters` 層の公開アダプタ・ローダを再エクスポートする |
| `patterns/harness/src/patterns_harness/adapters/files.py` | Create | 平文 Cedar ポリシー/スキーマおよび MCP ピン JSON のファイル読込を行う |
| `patterns/harness/src/patterns_harness/adapters/cedar.py` | Create | H-1 の `cedarpy` 評価ラッパーと全異常系 fail-closed 変換を隔離実装する |
| `patterns/harness/src/patterns_harness/adapters/checkpoint_store.py` | Create | H-4 (R4.1) の PostgreSQL 台帳削除境界から独立した原子的・単調増加 `FileCheckpointStore` を実装する |
| `patterns/harness/src/patterns_harness/adapters/postgres_ledger.py` | Create | H-4 の PostgreSQL 権限分離 DDL 構築と排他ロック付きハッシュ連鎖監査台帳ストア（`CheckpointStore` 必須連携・`verify()`）を実装する |
| `patterns/harness/src/patterns_harness/orchestration/__init__.py` | Create | `orchestration` 層の公開パイプラインを再エクスポートする |
| `patterns/harness/src/patterns_harness/orchestration/pipeline.py` | Create | MCP ピン・Cedar 認可・累積ガード・`needsApproval` 承認ゲート・監査台帳を合成し独立 2 ゲート並存を実行する |
| `patterns/harness/tests/support/__init__.py` | Create | テストサポートパッケージマーカーを配置する |
| `patterns/harness/tests/support/fakes.py` | Create | 決定論ユニットテスト用の `FakeClock`・`FakeLedgerConnection`・`InMemoryCheckpointStore`・`InMemoryAuditLedgerStore` を提供する |
| `patterns/harness/tests/unit/conftest.py` | Create | ユニットテスト実行時の外部ソケット接続を遮断する `block_network` フィクスチャを提供する |
| `patterns/harness/tests/unit/test_smoke.py` | Create | Python 3.14・依存下限・`block_network` 実効性を検証するスモークテストを配置する |
| `patterns/harness/tests/unit/test_layer_contract.py` | Create | H-5 のクリーン契約通過と逆方向 import 注入時の `lint-imports` 失敗を検証する |
| `patterns/harness/tests/unit/test_cedar_authz.py` | Create | H-1 の平文ポリシー評価、`forbid` 優先、fail-closed、`needsApproval` 独立並存を検証する |
| `patterns/harness/tests/unit/test_cumulative_guard.py` | Create | H-2 の split-to-evade 遮断、`now` 注入とシステム時計不使用 AST 検証、並行原子性レース不在を検証する |
| `patterns/harness/tests/unit/test_mcp_pin.py` | Create | H-3 の正規化 SHA-256 照合、未登録ブロック、`description` 1 文字改変 rug-pull を検証する |
| `patterns/harness/tests/unit/test_pii_masking.py` | Create | H-4 (R4.3) の各種 PII マスキングと生パターン残留時の fail-closed 書込拒否を検証する |
| `patterns/harness/tests/unit/test_audit_ledger_chain.py` | Create | H-4 (R4.1, R4.3) のハッシュ連鎖検証器（厳密単調 `seq`・正常欠番許容）、`FileCheckpointStore`（`flock` 排他・stale-writer 回帰・後退拒否・破損 fail-closed）、およびフェイク接続による `PostgresAuditLedger` の全経路をオフライン検証する |
| `patterns/harness/tests/integration/conftest.py` | Create | `patterns_contracts.pytest_live_guard` を再エクスポートし `EXPECT_LIVE_TESTS` 空振り緑を防止する |
| `patterns/harness/tests/integration/test_postgres_ledger.py` | Create | H-4 (R4.1–4.3) の実 PostgreSQL 権限分離（`UPDATE`/`DELETE`/`TRUNCATE` 拒否）と改ざん検知を検証する |
| `mise.toml` | Modify | `patterns:{setup,lint,format,typecheck,test,audit}` へ `patterns/harness`（`patterns:lint` に `uv run lint-imports` 含む）を追加し、`patterns:test:integration:harness` を新設する |
| `.github/workflows/patterns-ci.yml` | Modify | `paths` に `'patterns/harness/**'` を追加し、`postgres:17-alpine`・`lint-imports`・分離ステップ（`tests/unit --cov` と `EXPECT_LIVE_TESTS=7 pytest tests/integration`）付き `harness` ジョブを追加する |
| `.github/workflows/security.yml` | Modify | `patterns-pip-audit` マトリクスに `{ lane: harness, dir: patterns/harness }` を追加する |
| `docs/hub-intake-2026-12-harness.md` | Create | R6 の H-1〜H-5 検証記録・Evidence ledger・ハブ側制約照合・依存監査結果を記録する |
| `docs/README.md` | Modify | `## ハブへの取り込み` 表へ `hub-intake-2026-12-harness.md` の索引行を追加する |

## Error Handling & Edge Cases

- Cedar ポリシーに `permit` と `forbid` の両方が一致 → `forbid` が常に優先され `AuthzDecision(allowed=False, decision="deny", reasons=(...))` を返し、発火した `forbid` ID を記録する (maps to requirement 1.2)
- Cedar ポリシー構文不正、スキーマ不正/型違反、`Decision.NoDecision`、または `cedarpy` 評価器が任意例外を送出 → 例外を外部へ漏らさず `AuthzDecision(allowed=False, decision="deny", fail_closed_reason=...)` へ倒す（fail-closed） (maps to requirement 1.3)
- 人間が承認済み（`human_approved=True`）であっても Cedar が DENY → `HarnessPipeline` は Gate 1 で即座に拒否し、承認ゲートで上書きしない。逆に Cedar ALLOW でも `needsApproval=True` かつ未承認なら Gate 2 で `pending_approval` を返し、**累積ガードを消費しない**（承認再開後に 1 回分のみ消費する） (maps to requirement 1.4, 2.1, 2.3)
- 1 回あたりの金額（`amount_minor`）は上限未満だが時間窓内の複数回呼出合計または回数が上限超過 → `CumulativeDecision(allowed=False)` を返し、拒否した呼出は履歴に記録しない (maps to requirement 2.1)
- `now()` が naive `datetime` を返却、または `amount_minor < 0` / `bool` / `float` が渡された場合 → `ValueError` / `ValidationError` で即時拒否し不正状態を履歴に入れない (maps to requirement 2.2)
- 同一 `(user_id, tool_name)` に対し複数スレッド/コルーチンが同時到達 → 単一ロックのクリティカルセクションで「窓外剪定 → 判定 → 追記」を原子実行し、境界値での二重通過を構造的に防ぐ (maps to requirement 2.3)
- MCP ツールがピンファイルに未登録、ピンファイル内のハッシュ形式が 64 桁 hex でない、`inputSchema` に非有限 `float`（NaN/Inf）や非 JSON 値が含まれる、または `description` が 1 文字でも改変された場合 → fail-closed で即時ブロックし後続ゲート・ツール実行へ進まない (maps to requirement 3.1, 3.2)
- 監査イベントの任意テキスト列（`actor_id`・`tool_name`・`decision`・ネストした `payload` 値/キー/配列要素）に生 PII（メール・電話・クレカ・トークン等）が含まれる → `PiiMasker.sanitize_audit_input` が全列を `[REDACTED:<KIND>]` に置換した上で独立再スキャンを実施。マスカー不具合等で生パターンが 1 件でも残留した場合は `PiiLeakError` を送出して DB への追記を一切行わない（fail-closed） (maps to requirement 4.3)
- `provision_audit_ledger` / `PostgresAuditLedger` に不正な `table_name`・`app_role`（SQL インジェクション文字列を含む）が渡された場合 → `validate_sql_identifier` がカーソル実行前に `ValueError` で拒否し、正常識別子もすべて `psycopg.sql.Identifier` でクォート合成する (maps to requirement 4.2)
- 監査台帳の既存行が改ざん・中間削除・末尾削除・全削除・並替された場合 → `PostgresAuditLedger.verify()` が独立 `CheckpointStore` から必須ロードした `LedgerCheckpoint` を渡して `verify_chain(rows, expected_checkpoint=checkpoint)` を実行し、`row_hash_mismatch` / `sequence_order_invalid` / `prev_hash_mismatch` / `genesis_mismatch` / `tail_truncated_or_head_mismatch` として最初の異常 `seq` を特定して `valid=False` を返す（`seq` は `BIGSERIAL` のロールバック起因欠番を許容しつつ厳密増加のみ検証し、中間削除は `prev_hash` 連鎖不一致、末尾・全削除は必須 checkpoint 照合で別接続・新規インスタンスからも必ず検知する） (maps to requirement 4.1)
- 非空台帳に対し checkpoint が欠損・破損・読取不能な場合、または複数インスタンス/プロセスから古い `last_seq` で checkpoint を後退させようとした場合 → 読出時は `checkpoint_missing` / `checkpoint_unavailable` で fail-closed（`valid=False`）、書込時は `fcntl.flock(LOCK_EX)` 下の単調性検証により `CheckpointRegressionError` で拒否する (maps to requirement 4.1)
- `append` で DB `COMMIT` 後に `checkpoint_store.save` が失敗した場合 → 例外を伝播して loud-fail し、次回 `verify()` でも DB head と checkpoint の不一致を検知する（黙って成功扱いしない） (maps to requirement 4.1)
- アプリ DB ロールが `audit_ledger` に対し `UPDATE` / `DELETE` / `TRUNCATE` を試みる → PostgreSQL が `psycopg.errors.InsufficientPrivilege` を送出して拒否する (maps to requirement 4.2)
- 下位層（例: `domain` / `guards`）から上位層（例: `adapters` / `orchestration`）への逆方向 import、または `patterns_harness` 直下に未分類モジュールを追加 → `uv run lint-imports` が非ゼロ終了し、`mise run patterns:check` および CI `patterns-ci.yml` を赤にする (maps to requirement 5.1, 5.2)
- 実 PostgreSQL 環境変数 `HARNESS_PG_URL` 未設定時のオフライン実行 → `tests/integration/test_postgres_ledger.py` は skip（ローカル `mise run patterns:test` および CI ステップ 1 は `tests/unit` のみで完全オフライン 98%+ カバレッジ達成）。一方 CI ステップ 2 および `mise run patterns:test:integration:harness` は `EXPECT_LIVE_TESTS=7 uv run pytest tests/integration` を専用実行するため、統合テストが 1 件でも skip された場合は `pytest_live_guard` が確実にセッションを赤にする (maps to requirement 4.2, NFR-2)

## Constitution Compliance

`.sdd/memory/constitution.md`（Version 2.1.0）の全 MUST 原則との適合検証:

| Principle | Status | Notes |
|---|---|---|
| **1. 実行可能な契約を正本とする** | ✅ | 層境界は `import-linter` + `test_layer_contract.py`、時計不使用は AST テスト、セキュリティマトリクス登録は既存 `test_security_workflow_lanes.py`、Actions SHA 固定は `test_ci_workflows.py` で機械強制される |
| **2. 単一エントリポイントの品質ゲート** | ✅ | `mise.toml` の `patterns:lint`（`patterns:check` 配下）に `ruff` + `lint-imports` を統合し、CI `patterns-ci.yml` も同一コマンド群を実行する。bare command は使用しない |
| **3. 厳格な型安全性と境界検証** | ✅ | `patterns/harness/pyproject.toml` で `pyright` strict / Python 3.14 を強制。外部未型付け境界（`cedarpy`）は `adapters/cedar.py` 1 箇所へ封じ込め、trust boundary はすべて `extra="forbid"` の Pydantic モデルで検証する |
| **4. 独立レーンと非ベンダリング** | ✅ | `patterns/harness/` を独立 `uv` プロジェクト（独自 `pyproject.toml` / `uv.lock` / `.python-version`）として新設。`patterns/hitl/` 等他レーンからの直接 import・コピーを行わず、`patterns/contracts` には新規モデルを足さず dev-only で `pytest_live_guard` のみ参照する |
| **5. 仕様・テスト・実装の追跡可能性** | ✅ | 全コンポーネント・ファイル・エラー境界が数値 Requirement ID に追跡可能。実装時は TDD（Red → Green → Refactor）と `tasks.md` の `_Boundary:_` に従う |
| **6. Python ベータ検証レーンとしての境界** | ✅ | ハブのコードを本リポジトリへ vendor せず、ハブへはコードコピーではなく `docs/hub-intake-2026-12-harness.md`（Evidence ledger）経由で 1 項目 1 PR の根拠のみ渡す。R4.4 のハブ single-writer 則も変更しない |
| **Additional Constraints**（Coverage 98% / Security / Model IDs / Dependencies / Git） | ✅ | レーンカバレッジ下限 `fail_under = 98`（`branch = true`）、SQL 識別子検証＋`psycopg.sql.Identifier` 徹底、新規依存の gap・採用理由・影響レーン・撤退条件を本計画 §Interfaces/Contracts #6 と `docs/` へ記録、モデル ID ハードコードなし、`security.yml` マトリクスへ `harness` 同時登録 |

## Requirements Traceability

| Requirement ID | Component(s) |
|---|---|
| 1.1 | `DomainModels`, `CedarAuthorizer`, `HarnessPipeline` |
| 1.2 | `DomainModels`, `CedarAuthorizer`, `HarnessPipeline` |
| 1.3 | `CedarAuthorizer`, `HarnessPipeline` |
| 1.4 | `CedarAuthorizer`, `ApprovalGate`, `HarnessPipeline` |
| 2.1 | `DomainModels`, `CumulativeGuard`, `HarnessPipeline` |
| 2.2 | `DomainModels`, `CumulativeGuard`, `HarnessPipeline` |
| 2.3 | `CumulativeGuard` |
| 3.1 | `DomainModels`, `McpPinVerifier`, `HarnessPipeline` |
| 3.2 | `McpPinVerifier` |
| 4.1 | `DomainModels`, `HashChainLedger`, `HarnessPipeline` |
| 4.2 | `HashChainLedger`（`provision_audit_ledger` + 実 PostgreSQL 統合テスト） |
| 4.3 | `DomainModels`, `PiiMasker`, `HashChainLedger`, `HarnessPipeline` |
| 4.4 | `HashChainLedger`, `IntakeEvidenceLedger` |
| 5.1 | `LayerBoundaryContract`, `DomainModels` |
| 5.2 | `LayerBoundaryContract`（`test_layer_contract.py`） |
| 6.1 | `IntakeEvidenceLedger` |
| 6.2 | `IntakeEvidenceLedger` |
| NFR-1 | `LayerBoundaryContract`（`pyproject.toml` / `uv.lock` / `pip-audit`）, `IntakeEvidenceLedger` |
| NFR-2 | `LayerBoundaryContract`（`block_network` + `pytest_live_guard`）, `CumulativeGuard`, `McpPinVerifier`, `HashChainLedger`（`EXPECT_LIVE_TESTS`） |
| NFR-3 | `LayerBoundaryContract`（独立 `patterns/harness/` uv プロジェクト、ルート無変更） |
