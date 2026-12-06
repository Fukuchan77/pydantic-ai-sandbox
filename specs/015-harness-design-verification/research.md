# 015-harness-design-verification — Discovery & Research Log

作成日: 2026-12-05

## Discovery type

New feature (full) — `patterns/` 配下に新しい独立検証レーン `patterns/harness/` を構築し、3 つの新規外部依存（`cedarpy`, `import-linter`, `psycopg[binary]`）と PostgreSQL 統合テスト基盤を導入するため Full discovery を実施した。

## Investigations

### I-1: 既存 `patterns/hitl/` の実態と非ベンダリング制約

- **Question**: `spec.md` が参照する `patterns/hitl/` は DBOS を実装しているか。また `patterns/harness/` から直接 import できるか。
- **Findings**:
  - `patterns/hitl/` はインメモリ `InMemorySessionStore` + pydantic-ai v2 `DeferredToolRequests` / `ApprovalRequired` 実装であり、DBOS 依存は存在しない（DBOS は `patterns/hitl/README.md` に将来課題として記載のみ）。
  - `patterns/hitl/src/patterns_hitl/agent.py:137-155` は受信者 allow-list（`_known_recipient`）と承認ゲート（`ApprovalRequired`）の独立 2 ゲート設計を実演している。
  - Constitution Principle IV および `AGENTS.md` はレーン間のコード共有・直接 import・copy-paste を禁止している。したがって `patterns/harness/` は `patterns/hitl` を import せず、`needsApproval` 相当の承認ゲートを最小構成で独立実装して R1.4（Cedar 層との並存）を検証する。
- **Evidence**: `patterns/hitl/pyproject.toml:1-51`, `patterns/hitl/src/patterns_hitl/harness.py:1-205`, `patterns/hitl/src/patterns_hitl/agent.py:92-156`, `patterns/hitl/src/patterns_hitl/audit.py:1-150`, `AGENTS.md`

### I-2: リポジトリ横断の構造テスト・CI ガード要件

- **Question**: `patterns/harness/` を depth-1 独立レーンとして追加すると、どの既存テストやワークフローが反応するか。
- **Findings**:
  - `tests/unit/test_security_workflow_lanes.py:51-60,97-106` が `patterns/*/pyproject.toml` を自動検出し、`.github/workflows/security.yml` の `patterns-pip-audit` マトリクスに `{ lane: harness, dir: patterns/harness }` が無いとルートゲートを赤にする。
  - `tests/unit/test_no_hardcoded_model_ids.py:45` は `patterns/*/src` を自動走査する。
  - `tests/unit/test_ci_workflows.py:28-30` は `.github/workflows/*.yml` の全 `uses:` 行に 40 桁 SHA + `# vX.Y.Z` コメントを要求する。
  - `tests/unit/test_ci_usage_policy.py:79-98` は `patterns-ci.yml` / `security.yml` での `push:` トリガ追加を禁止し、`pull_request:` 維持を要求する。
  - `patterns/contracts/tests/unit/test_contract_drift.py:49-61` は明示列挙された 11 件の README と `patterns_contracts.__all__` の一致を検査する。`patterns/rate-limit/` と同じく `patterns_contracts` へ新規モデルを追加せず、dev 依存として `pytest_live_guard` のみ利用すれば既存契約ドリフトガードと干渉しない。
- **Evidence**: `tests/unit/test_security_workflow_lanes.py`, `tests/unit/test_ci_workflows.py`, `tests/unit/test_ci_usage_policy.py`, `patterns/contracts/tests/unit/test_contract_drift.py`

### I-3: サービスコンテナ統合テストとカバレッジ下限（98%）の両立パターン

- **Question**: R4.2（実 PostgreSQL での権限拒否テスト）を NFR-2（オフライン決定論ユニットテスト）と既存レーン同等の `fail_under = 98` カバレッジ基準と両立させる前例はあるか。
- **Findings**:
  - `patterns/rate-limit/` が完全な前例である。
    - `mise.toml:318-320`: `patterns:test:integration:rate-limit` が環境変数 + `EXPECT_LIVE_TESTS=<n>` を渡して `tests/integration` を実行。
    - `.github/workflows/patterns-ci.yml:409-464`: `rate-limit` ジョブが `services:` に `redis:7-alpine`（healthcheck 付き）を起動し、PR ごとに unit + integration を実行。
    - `patterns/rate-limit/tests/integration/conftest.py`: `patterns_contracts.pytest_live_guard` を 1 行再エクスポートして空振り緑を防止。
  - さらにローカルのオフライン `mise run patterns:test`（`uv run pytest --cov`、PG 未接続で integration skip）でも 98% 以上を維持するため、PostgreSQL リポジトリは薄い DB-API プロトコル（`DbConnection` / `DbCursor`）を受け取り、ユニットテストで SQL・連鎖計算・PII 拒否・例外境界を 100% 網羅する。
- **Evidence**: `mise.toml:202-215,313-321`, `.github/workflows/patterns-ci.yml:401-464`, `patterns/rate-limit/pyproject.toml`, `patterns/rate-limit/tests/integration/test_redis.py`

### I-4: 外部ライブラリ（`cedarpy`, `import-linter`, `psycopg[binary]`）の Python 3.14 互換と API 契約

- **Question**: 3 つの新規依存は Python 3.14 で動作するか。API 署名・設定形式・ビルド要件は何か。
- **Findings**:
  - `cedarpy`（`k9securityio`、Rust Cedar Policy バインディング）: v4.1+ は Cedar 本体と major.minor 同期。Python 3.10〜3.14 向けバイナリ wheel（Linux/macOS x86_64 & arm64）を配布。`is_authorized(request, policies, entities, schema=...)` が `AuthzResult`（`.decision`, `.allowed`, `.diagnostics.reasons`, `.diagnostics.errors`）を返す。`schema` 引数は JSON 文字列または辞書（実装時の `uv sync` で実バージョンにおける exact signature と `py.typed` 有無を検証し、`adapters/cedar.py` に型境界を封じる）。
  - `import-linter`（pure Python）: Python 3.14 構文対応。`pyproject.toml` の `[tool.importlinter]` + `[[tool.importlinter.contracts]]`（`type = "layers"`, `exhaustive = true`）をネイティブ解釈し、`lint-imports` CLI が違反時に非ゼロ終了する。公開 Python API は `read_configuration()` のみのため、R5.2 の逆方向 import 検証テストは `subprocess.run(["lint-imports", ...])` で CLI 契約を直接実行する。
  - `psycopg[binary]`（Psycopg 3）: v3.3+ が Python 3.14 を公式サポート。`psycopg-binary` は `libpq` 同梱バイナリ wheel でビルドスクリプト不要、`py.typed` 完備。`psycopg.sql` でロール名・テーブル識別子を安全に構成でき、`psycopg.errors.InsufficientPrivilege` で R4.2 の権限拒否を厳密に型検証できる。
- **Evidence**: PyPI / 公式ドキュメント調査（2026-12-05）。最終解決版・wheel 検証・`pip-audit` 結果は実装タスク 1 で `uv.lock` と `docs/hub-intake-2026-12-harness.md` へ確定記録する（NFR-1）。

## Existing patterns to reuse

| Pattern | Location | Why reuse |
|---|---|---|
| Depth-1 独立検証レーン構成（`pyproject.toml` / `uv.lock` / `.python-version` / `src` / `tests/{unit,integration,support}`） | `patterns/rate-limit/` | ルートや他レーンと依存・Python 版を完全分離する確立パターン（NFR-3 / Constitution IV） |
| `patterns-contracts` dev-only パス依存 + `pytest_live_guard` 1 行再エクスポート | `patterns/rate-limit/pyproject.toml:42-62`, `patterns/rate-limit/tests/integration/conftest.py` | 契約モデルを追加せず `EXPECT_LIVE_TESTS` 空振り緑防止だけを再利用可能 |
| Service container 付き PR 統合ジョブ | `.github/workflows/patterns-ci.yml:409-464` | Redis 前例を `postgres:17-alpine` へ横展開することで R4.2 を PR ごとに実機検証可能 |
| 独立 2 ゲート原則（受信者 allow-list × 承認ゲート） | `patterns/hitl/src/patterns_hitl/agent.py:92-156` | 「片方の通過/承認が他方の免除にならない」構造の参照モデル（実装は非ベンダリングで独立作成） |
| `block_network` ユニットテスト遮断フィクスチャ | `patterns/deep-research/tests/unit/conftest.py` / `patterns/rate-limit/` | NFR-2 の「ユニットテストはネットワーク非依存」を機械的に保証 |
| Evidence ledger + 項目別検証記録フォーマット | `docs/hub-intake-2026-10.md` | R6.1 / R6.2 の要求フォーマットそのもの |

## External dependencies

| Dependency | Version | Purpose | Verified |
|---|---|---|---|
| `cedarpy` | `>=4.1.0`（実装時 `uv.lock` で確定） | H-1: Rust Cedar Policy エンジンによる引数レベル認可・スキーマ検証 | 2026-12-05 PyPI 調査済み（Python 3.14 wheel 提供）。`uv lock` / `pip-audit` / wheel-only 確認は Task 1 で実施 |
| `psycopg[binary]` | `>=3.3.0`（実装時 `uv.lock` で確定） | H-4: PostgreSQL 監査台帳への append / verify および実機ロール権限テスト | 2026-12-05 PyPI 調査済み（3.3+ で Python 3.14 公式対応、`libpq` 同梱 wheel）。`uv lock` / `pip-audit` は Task 1 で実施 |
| `pydantic` | `>=2.0` | 全層 trust boundary の型検証モデル（Constitution Principle 3） | ルートおよび全既存レーンで Python 3.14 検証済み |
| `import-linter` (dev) | `>=2.0`（実装時 `uv.lock` で確定） | H-5: `patterns_harness` 一方向層契約の静的強制（`lint-imports`） | 2026-12-05 PyPI 調査済み（pure Python、Python 3.14 構文対応）。dev 依存限定 |
| `patterns-contracts` (dev, path) | `../contracts` (editable) | `pytest_live_guard`（`EXPECT_LIVE_TESTS`）による R4.2 統合テストの空振り緑防止 | 既存リポジトリ内パッケージ（`patterns/rate-limit/` と同一配線） |
| `ruff`, `pyright`, `pytest`, `pytest-asyncio`, `pytest-cov`, `pip-audit` (dev) | 既存レーン標準 | 品質ゲート（lint / format / strict typecheck / test / coverage 98% / audit） | 全既存 Python 3.14 レーンで検証済み |

## Architecture decisions

### ADR-1: `patterns/harness/` を depth-1 独立検証レーン（Python 3.14）として新設する

- **Context**: NFR-3 は「`patterns/harness/` は `patterns/` の他レーンと独立した uv プロジェクトにし、ルートの依存を増やさない」と定める。Constitution Principle IV はレーン間の直接 import・copy-paste・単一 workspace 統合を禁止している。
- **Decision**: `patterns/rate-limit/` と同じく depth-1 の独立 `uv` プロジェクト `patterns/harness/`（`.python-version = 3.14`、`requires-python = ">=3.14"`、パッケージ名 `patterns_harness`）を新設する。`patterns/contracts` には新規モデルを足さず、`pytest_live_guard` 用の dev パス依存のみ張る。
- **Alternatives**: (a) `patterns/hitl/` への同居拡張 → NFR-3・L7 違反かつ依存閉包汚染のため棄却。(b) `patterns_contracts` へハーネス契約を追加 → 複数フレームワーク比較や横断共有対象ではないため過剰（`tech.md` §11 違反）として棄却。
- **Consequences**: `mise.toml`・`.github/workflows/patterns-ci.yml`・`.github/workflows/security.yml`（`test_security_workflow_lanes.py` 連動）に `harness` エントリを同一変更で追加する義務が生じる。

### ADR-2: `patterns_harness` の 4 層一方向契約（`import-linter`, `exhaustive = true`）と集約ゲート配線

- **Context**: R5.1 は `patterns/harness/` に一方向層依存契約を `import-linter` で強制し集約ゲートで実行することを要求し、R5.2 は逆方向 import が契約を失敗させるケースを要求する。Constitution Principle II はローカル集約ゲートと CI の一致を要求する。
- **Decision**: `patterns_harness` を上位から下位へ `orchestration` → `adapters` → `guards` → `domain` の 4 層に分割し、`patterns/harness/pyproject.toml` の `[tool.importlinter]` に `root_package = "patterns_harness"`, `exclude_type_checking_imports = false` を設定し、`[[tool.importlinter.contracts]]` に `type = "layers"`, `containers = ["patterns_harness"]`, `layers = ["orchestration", "adapters", "guards", "domain"]`, `exhaustive = true`（`exhaustive = true` は `containers` 指定＋相対レイヤ名が必須）で宣言する。`mise.toml` の `patterns:lint`（`patterns:check` の依存タスク）で `(cd patterns/harness && uv run ruff check . && uv run lint-imports)` を実行し、`.github/workflows/patterns-ci.yml` の `harness` ジョブにも `uv run lint-imports` ステップを追加する。R5.2 は `tests/unit/test_layer_contract.py` が `tmp_path` へパッケージ複製＋逆方向 import 注入を行い、`subprocess.run(["lint-imports", ...])` の非ゼロ終了と違反報告を検証する。
- **Alternatives**: (a) 2 層のみの粗い分割 → 外部ライブラリ境界（`cedarpy` / `psycopg`）と純粋防御ロジック（累積ガード・MCP ピン・PII・ハッシュ検証）の分離が表現できない。(b) `exclude_type_checking_imports = true` → 型注釈経由の逆方向結合を許してしまうため不採用（下位層は上位層を型注釈でも知らない設計とする）。(c) `import-linter` 内部 Python API 直接呼び出し → 公式公開 API は `read_configuration()` のみで破壊的変更リスクが高いため CLI 実行を採る。
- **Consequences**: `patterns_harness` 直下に未分類モジュールを置くと `exhaustive = true` で即座に失敗する（意図通りの保護）。型共有が必要なインターフェースはすべて最下位 `domain` に Protocol / Pydantic モデルとして置く。

### ADR-3: H-1 Cedar 認可は `adapters/cedar.py` に隔離し、fail-closed と独立 2 ゲート並存を強制する

- **Context**: R1.1–1.4 は `cedarpy` + 型付きスキーマ + `patterns/harness/policies/` 平文ポリシー、`forbid` 優先と DENY 理由記録、不正入力/例外時の fail-closed、`needsApproval` ゲートとの独立並存を要求する。Constitution Principle 3 は外部未型付け境界の `Any` をアダプタに封じることを要求する。
- **Decision**: `patterns_harness.adapters.cedar` が `cedarpy.is_authorized` とスキーマ/ポリシー読込をカプセル化し、戻り値を `domain.models.AuthzDecision` へ正規化する。`Decision.Allow` かつ `diagnostics.errors` が空の場合のみ `allowed=True` とし、`NoDecision`・構文/スキーマエラー・任意例外はすべて `allowed=False` + `fail_closed_reason` へ倒す。承認ゲートは `guards/approval.py`（`needs_approval` 判定）と `orchestration/pipeline.py`（Gate 1: Cedar → Gate 2: 承認ゲート）で独立並存させ、人間承認済みでも Cedar `forbid` をバイパス不可、Cedar `allow` でも `needs_approval` を免除不可であることを証明する。
- **Alternatives**: (a) 承認ゲートの中に Cedar 判定を埋め込む → 2 ゲートの独立性（R1.4）が曖昧になり、ハブの「2 つの独立ゲートを維持」方針と乖離するため棄却。(b) `cedarpy` の例外を呼び元へ素通しする → R1.3 の fail-closed 要件を満たさないため棄却。
- **Consequences**: `adapters/cedar.py` に限定的な `except Exception`（`# noqa: BLE001` + R1.3 fail-closed 根拠コメント）を 1 箇所持つ。

### ADR-4: H-2 時間窓累積ガードは `now: Callable[[], datetime]` 必須注入 + 単一ロック原子更新とする

- **Context**: R2.1–2.3 は `(user_id, tool_name)` の時間窓内合計・回数上限（split-to-evade 防止）、システム時計禁止・`now` callable 注入、検査と履歴書込の原子性（レース不在のテスト証明）を要求する。
- **Decision**: `patterns_harness.guards.cumulative.CumulativeGuard` は `now: Callable[[], datetime]` を必須引数（既定値なし）とし、naive datetime を `ValueError` で拒否する。内部は `threading.Lock` による単一クリティカルセクション内で「窓外剪定 → 合計/回数判定 → 許可時のみ履歴追記」を原子的に実行する。非同期呼び出し向けには同一クリティカルセクションを `asyncio.Lock`（または同期ロック直結の `async def check_and_record_async`）で提供し、テスト用にチェック直後・書込直前に割り込みフックを挿し込める設計で、マルチスレッド (`threading.Barrier`) と非同期 (`asyncio.gather`) の両方でレース不在を証明する。さらに `tests/unit/test_cumulative_guard.py` に `guards/cumulative.py` の AST 検査を含め、`time` モジュールや `datetime.now` / `datetime.utcnow` 呼び出しが存在しないことを機械保証する。
- **Alternatives**: (a) `patterns/rate-limit` の `limits` を流用 → 金額等の任意数値の累積和 (`sum`) に対応できず、内部時計がシステム時計依存のため R2.1・R2.2 に不適合。(b) PostgreSQL ベースの累積ガード → NFR-2（「PostgreSQL は R4.2 の実機テストだけが使う」）に違反するため棄却。
- **Consequences**: インプロセス共有状態（単一プロセス内原子性）の検証に焦点を絞る。分散環境での Redis/PG 原子化（Lua / `SELECT FOR UPDATE`）への展開条件は R6 検証記録へ明記する。

### ADR-5: H-3 MCP ツール定義ピン留めは正規化 JSON の SHA-256 とコミット済みピン JSON で行う

- **Context**: R3.1–3.2 は `name` / `description` / `inputSchema` の正規化 SHA-256 算出、未登録/不一致時のブロック、および `description` 1 文字改変の検知（rug-pull テスト）を要求する。
- **Decision**: `patterns_harness.guards.mcp_pin` が再帰的 `JsonValue` として境界検証（非有限 `float`・非 JSON 値拒否、整数値 `float` の `int` 正規化、文字列・キーの Unicode NFC 正規化）した `{"name": ..., "description": ..., "inputSchema": ...}` を `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)` で正規化して SHA-256 16 進小文字ダイジェストを算出する。コミット済みピンストアは `patterns/harness/pins/mcp_tools.json`（`{tool_name: sha256_hex}`）とし、`adapters/files.py` が読込、`guards/mcp_pin.py` が定数時間比較 (`hmac.compare_digest`) で照合する。未登録ツール・不一致ハッシュ・不正ピン形式はいずれもブロック（fail-closed）する。
- **Alternatives**: (a) Python `repr()` や `pickle` によるハッシュ化 → 非決定的・セキュリティリスク（`S` ルール違反）のため棄却。(b) 外部 JCS (RFC 8785) ライブラリ追加 → `inputSchema` は標準 JSON Schema オブジェクト（整数・文字列・真偽値・配列・オブジェクト）であり標準ライブラリ `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)` で十分に決定的かつ依存ゼロを保てる（浮動小数点エッジケースは記録に明記）。
- **Consequences**: 依存追加ゼロで完全決定論。

### ADR-6: H-4 ハッシュ連鎖監査台帳は二段 PII 防御 + DB-API Protocol 抽象 + 実 PostgreSQL ロール検証とする

- **Context**: R4.1–4.4 はハッシュ連鎖テーブルと改ざん/削除/並替検知器、実 PostgreSQL でのアプリロール `UPDATE`/`DELETE`/`TRUNCATE` 拒否証明、追記前 PII マスキング＋残留時 fail-closed 拒否、およびハブ single-writer 則不変を要求する。NFR-2 はオフラインユニットテストの決定論性と実 PG テストの既存統合レーン準拠を要求する。
- **Decision**:
  - **純粋ロジック (`guards/pii.py`, `guards/ledger.py`)**:
    - `PiiMasker.sanitize_audit_input` が監査イベントの全テキスト列（`actor_id`・`tool_name`・`decision`・再帰的 `payload`）に対して正規表現ベースで PII（メール・電話・クレカ番号・Bearer/API トークン・SSN/マイナンバー相当）を `[REDACTED:<KIND>]` へ置換後、独立の残留検出関数 `find_raw_pii` で全列＋直列化結果を再検査し、1 件でも残っていれば `PiiLeakError` で fail-closed 拒否する。
    - `compute_row_hash` と `verify_chain(rows, *, expected_checkpoint)` が `GENESIS_HASH = "0" * 64`、`seq` の厳密単調増加（`BIGSERIAL` ロールバック起因の正常欠番を許容し逆転/重複を `sequence_order_invalid` として拒否）、`prev_hash` 連鎖（中間削除・並替検知）、`row_hash` 再計算（改ざん検知）、および独立 `CheckpointStore` から必須ロードした `LedgerCheckpoint` との照合（末尾削除・全削除・checkpoint 欠損/破損 fail-closed 検知）を検証する。
  - **独立 Checkpoint アンカー (`adapters/checkpoint_store.py`)**:
    - `FileCheckpointStore` が PostgreSQL 台帳の削除権限から独立したローカルファイルへ `LedgerCheckpoint(last_seq, head_hash)` を保存する。`<path>.lock` 上の `fcntl.flock(LOCK_EX)` で「読出 → 単調性検証 → 一時ファイル書込＋`fsync` → `os.replace` → 親ディレクトリ `fsync`」を単一クリティカルセクション化し、複数インスタンス/プロセス間の stale-writer 後退を防ぐ。破損・読取不能時は `CheckpointError` で fail-closed。
  - **PostgreSQL アダプタ (`adapters/postgres_ledger.py`)**:
    - `psycopg[binary]>=3.3` を使用。`table_name` は最大 55 文字（導出 `<table_name>_seq_seq` が PostgreSQL 63 バイト上限に収まる範囲）、`app_role` / sequence 名は最大 63 文字の `^[a-z_][a-z0-9_]*$` で厳格検証し、全 DDL/DML 識別子を `psycopg.sql.Identifier` で安全合成する。`CheckpointStore` を必須注入し、`append` の `COMMIT` 直後に checkpoint を更新、`verify()` で台帳全行＋checkpoint 必須ロードを自動検証する。接続抽象 `LedgerConnection` Protocol を受けるため、ユニットテストはフェイク接続で SQL・識別子拒否・トランザクションロック (`LOCK TABLE ... IN EXCLUSIVE MODE`)・連鎖計算・全列 PII 拒否・checkpoint 連携をオフラインで 100% カバーする。
    - DDL ヘルパ `provision_audit_ledger(admin_conn, app_role=...)` がテーブル作成後、`REVOKE ALL ON TABLE ... FROM PUBLIC`、`REVOKE UPDATE, DELETE, TRUNCATE ON TABLE ... FROM <app_role>`、`GRANT INSERT, SELECT ON TABLE ... TO <app_role>`、`GRANT USAGE, SELECT ON SEQUENCE ... TO <app_role>` を設定する。
  - **実機統合テスト (`tests/integration/test_postgres_ledger.py`)**:
    - `HARNESS_PG_URL` 未設定時は skip。CI（`patterns-ci.yml` の `harness` ジョブ）は `postgres:17-alpine` service container を起動し、`uv run pytest tests/unit --cov`（オフライン 98% カバレッジ）と `EXPECT_LIVE_TESTS=7 uv run pytest tests/integration`（`tests/integration` 専用実行でユニットテスト件数による空振り緑偽装を完全に排除、ロールバック欠番許容テストおよび別接続・新規インスタンスによる末尾削除検知テストを含む）の 2 ステップへ分離して PR ごとに実行する。
- **Alternatives**: (a) `asyncpg` 採用 → `psycopg[binary]>=3.3` の方が Python 3.14 公式サポート・同期/非同期両対応・`psycopg.sql` 識別子クォート・`py.typed` 完備で優位。(b) 実 PG だけでテスト → ローカルオフライン `mise run patterns:test` のカバレッジ 98% 要件を満たせなくなるため棄却。
- **Consequences**: オフライン 98%+ カバレッジと PR ごとの実 PostgreSQL 権限証明を両立できる。

### ADR-7: R6 取り込み記録は `docs/hub-intake-2026-12-harness.md` へ集約し `docs/README.md` に登録する

- **Context**: R6.1–6.2 は H-1〜H-5 各項目の検証記録を `docs/hub-intake-2026-10.md` 形式で `docs/` 配下へ残し、照合したハブ側制約と解除可否を明記することを要求する。
- **Decision**: `docs/hub-intake-2026-10.md` と同じ単一 ledger 文書形式にならい、`docs/hub-intake-2026-12-harness.md` を作成する（§1 Evidence ledger 正規化表で H-1〜H-5 を一覧管理し、§2〜§6 で各項目ごとの resolved versions・install script 判断・コマンド/結果・閉じるギャップ・ハブ側制約と解除可否・1 項目 1 PR 向けチェックリストを詳述、§7 に依存・`pip-audit` サマリを置く）。`docs/README.md` の「ハブへの取り込み」表へ 1 行追記する。
- **Alternatives**: 5 ファイル分割 (`docs/harness-h1.md` 〜 `h5.md`) → `hub-intake-2026-10.md` の Evidence ledger 形式から外れ、横断の依存/監査サマリが分散するため棄却。
- **Consequences**: ハブ側 PR ごとに `docs/hub-intake-2026-12-harness.md#h-1` 等のアンカーリンクで参照できる。

## Risks & open questions

- ⚠️ **`cedarpy` の型スタブ有無と `pyright strict` 摩擦** — mitigation: `cedarpy` 呼び出しを `adapters/cedar.py` 1 ファイルへ封じ、必要時のみ理由付き・エラーコード指定の `# pyright: ignore[...]` をアダプタ内へ局所化する（Constitution Principle 3）。Task 1 の `uv sync` 直後に実パッケージの `.pyi` / `py.typed` 有無を確認して記録する。
- ⚠️ **`cedarpy` の `schema` 引数仕様（JSON 文字列 vs Cedar スキーマ構文）** — mitigation: Task 1 の依存導入時にインストール済み `cedarpy` の `is_authorized` シグネチャと `Schema` API を実測確認し、動作する正確な型付きスキーマ形式を `policies/` と `docs/hub-intake-2026-12-harness.md` に確定記録する。
- ⚠️ **依存のインストールスクリプト有無と `pip-audit`（NFR-1）** — mitigation: `cedarpy` / `psycopg[binary]` / `import-linter` および推移依存について `uv lock` 後に wheel 配布有無・sdist/install script 有無・`uv run pip-audit` 0 件を確認し、許可判断を `docs/hub-intake-2026-12-harness.md` へ明記する。
- ⚠️ **ハブ側の具体的制約条項（ADR-0001 / `RECIPIENT_ALLOWLIST` / single-writer 則 / ADR-0011）の最新表記確認** — mitigation: 本リポジトリ内 `spec.md`・`docs/cross-repo-adoption-backlog.md`・`docs/hub-intake-2026-10.md` で確認できる範囲を基準に記録し、ハブ未参照の外部事実（設計書の CVE・他社事例等）は「未検証・一次情報確認が必要」と明示して憶測で書かない（`spec.md` L13）。
- ⚠️ **PostgreSQL 権限テストでのスーパーユーザ・ロール切替（R4.2）** — mitigation: `postgres:17-alpine` の接続ユーザ（スーパーユーザ）で一時テストロール（`NOSUPERUSER NOCREATEDB NOCREATEROLE`）を作成して権限を `REVOKE`/`GRANT` し、そのロールの別接続で `INSERT`/`SELECT` 成功と `UPDATE`/`DELETE`/`TRUNCATE` 失敗を証明した後にクリーンアップする。
