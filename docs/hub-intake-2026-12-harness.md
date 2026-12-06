# ハブへの取り込み候補: Agentic AI ハーネス設計検証（2026-12-06）

- **作成日**: 2026-12-06
- **宛先**: `vaz-agentic-ai-next`（差分レビュー・採否の正本はハブ側 `docs/agentic-harness-design-review.md` および `docs/adr/0011-harness-design-intake.md`）
- **検証レーン**: [`patterns/harness/`](../patterns/harness/README.md)（Spec `015-harness-design-verification`、独立 `uv` プロジェクト、Python 3.14 / CPython 3.14.5）
- **取り込み手順**: ハブ `docs/dependency-policy.md` §8.2 に従う（**1 項目 1 PR**、本検証記録へのリンク付き、**設定ファイル・実装ファイルのコピー禁止**、ハブ側で再実装する）

散文は日本語、識別子・パス・コードは英語。

**未検証の外部事実に関する注意（`spec.md` 前提）**: 承認者 `Fukuchan77` が持ち込んだハーネス設計書が挙げる外部事実（CVE 番号、ツールの版、各社の導入事例）は本検証では未検証である。ハブへ取り込む各 PR では、必要に応じて一次情報で再検証すること。また、設計書の版指定（Python 3.12、pydantic-ai 0.1、LiteLLM 1.65 など）には従わず、現行の `patterns/harness/uv.lock`（Python 3.14.5）で検証した。DBOS から Inngest（ハブ ADR-0005）への置き換え、Kata/gVisor/MinIO WORM アーカイブ、TypeScript 版（`@cedar-policy/cedar-wasm` 等）は Out of Scope としている。

---

## 1. Evidence ledger（正規化表）

status は [`hub-intake-2026-10.md`](./hub-intake-2026-10.md) と同一の語彙（`landed` / `verified` / `proposed` / `already-present` / `waiting` / `rejected`）で管理する。完了・不採用になった行も削除せず、判断履歴として保持する。

| ID | 項目 | status | 根拠・次の条件（確認日: 2026-12-06） |
|---|---|---|---|
| H-1 | Cedar による引数レベル認可（`cedarpy` + 型付きスキーマ + 平文ポリシー + `needsApproval` 独立 2 ゲート並存） | `verified` | `cedarpy==4.12.2`（CPython 3.14.5 wheel、`py.typed` 完備）。`test_cedar_authz.py` 11 passed（`forbid` 優先・`@id` 理由記録・不正構文/スキーマ/`NoDecision`/例外/不正結果時の fail-closed・`arguments` 予約キー上書き拒否・`HarnessPipeline` 上の `tool.name == request.tool_name` 結合強制と独立 2 ゲート並存）。`pip-audit` 0 件。次: ハブ ADR-0011 承認後、TypeScript 版（`@cedar-policy/cedar-wasm`）または Python 側で 1 PR 再実装 |
| H-2 | 時間窓の累積ガード（split-to-evade 遮断、`now` 注入、並行原子性） | `verified` | 標準ライブラリのみ（追加依存ゼロ）。`test_cumulative_guard.py` 7 passed（`sum_limit_exceeded` / `count_limit_exceeded`、拒否時非記録、`FakeClock` 剪定、AST による `time` / `datetime.now` 不使用証明、8 スレッド `threading.Barrier`・8 コルーチン `asyncio.gather`・同期/非同期混在並行すべてで単一ロック下の境界値レース不在証明、`guards/cumulative.py` カバレッジ 100%）。次: ハブ本番の分散複数プロセス環境では Redis Lua または PostgreSQL `SELECT FOR UPDATE` で原子性を再実装する |
| H-3 | MCP ツール定義のピン留め（正規化 JSON SHA-256 + 1 文字改変 rug-pull 検知） | `verified` | 標準ライブラリのみ（追加依存ゼロ）。`test_mcp_pin.py` 6 passed（キー順・整数値 `float` `1.0`/`-0.0`・Unicode NFC/NFD 正規化・ピン辞書および `inputSchema` 内 NFC キー衝突の fail-closed 拒否・ネスト深さ上限 64、`pins/mcp_tools.json` 定数時間照合、未登録/不正形式/1 文字改変 rug-pull の fail-closed ブロック、`guards/mcp_pin.py` カバレッジ 100%）。パイプライン上の `tool.name == request.tool_name` 結合強制は `test_cedar_authz.py` にて検証済み。次: ハブの MCP クライアント接続層へ 1 PR で再実装 |
| H-4 | ハッシュ連鎖の監査台帳（二段 PII マスキング＋独立 `FileCheckpointStore`＋PostgreSQL ロール権限分離） | `verified` | `psycopg==3.3.9` + `psycopg-binary==3.3.9`（CPython 3.14.5 wheel、`pip-audit` 0 件）。オフラインユニット検証（`test_pii_masking.py` 5 passed / 100%、`test_audit_ledger_chain.py` 7 passed / `guards/ledger.py`・`adapters/postgres_ledger.py` 100%・`FileCheckpointStore` 読取専用ロック/`OSError -> CheckpointError` fail-closed、`EXPECT_LIVE_TESTS=7` 空振り緑防止 exit 1）に加え、PR #65 CI `.github/workflows/patterns-ci.yml` `harness` ジョブ（run `47602063479` / `bf648ea`, `postgres:17-alpine`, `EXPECT_LIVE_TESTS=7`）で実 PostgreSQL 7 テスト全通過を確認済み（`NOSUPERUSER NOCREATEDB NOCREATEROLE` アプリロールの `UPDATE`/`DELETE`/`TRUNCATE` 拒否＋`pg_advisory_xact_lock` 直列化）。次: 採用可否・書込主体の扱いはハブ ADR-0011（single-writer 則）の判断に従い 1 PR で再実装 |
| H-5 | 層境界テスト（`import-linter` 一方向 4 層契約 + 集約ゲート統合） | `verified` | `import-linter==2.17` + `grimp==3.20`（dev 依存限定、`pip-audit` 0 件）。`uv run lint-imports`（17 files / 25 dependencies、`One-way harness layer hierarchy KEPT`）が `mise run patterns:lint`（`patterns:check` 配下）と CI `patterns-ci.yml` に配線済み。`test_layer_contract.py` 4 passed（隔離 `tmp_path` 複製での逆方向 import 失敗・`exhaustive = true` 未分類モジュール失敗・空ルート規約・元ソース無変更を証明） |

### 1.1 実行環境・集約ゲート実測サマリ（2026-12-06）

| コマンド | exit | 実測結果 |
|---|---:|---|
| `(cd patterns/harness && uv lock && uv sync --all-groups)` | 0 | CPython 3.14.5、52 packages resolved、50 packages installed |
| `(cd patterns/harness && uv run lint-imports)` | 0 | `Analyzed 17 files, 25 dependencies. One-way harness layer hierarchy KEPT` |
| `(cd patterns/harness && uv run ruff check . && uv run ruff format --check .)` | 0 | All checks passed / 29 files already formatted |
| `(cd patterns/harness && uv run pyright)` | 0 | `0 errors, 0 warnings, 0 informations`（strict, Python 3.14） |
| `(cd patterns/harness && uv run pytest tests/unit --cov)` | 0 | **51 passed**、総カバレッジ **99.51%**（下限 98%、branch=true） |
| `(cd patterns/harness && uv run pytest --no-cov tests/integration)` | 0 | 7 skipped（`HARNESS_PG_URL` 未設定のためオフライン安全 skip） |
| `(cd patterns/harness && EXPECT_LIVE_TESTS=7 uv run pytest --no-cov tests/integration)` | 1 | `anti-false-green (P3): expected >= 7 live test(s) to execute but only 0 ran.`（空振り緑防止を確認） |
| PR #65 CI `patterns-ci/harness`（`postgres:17-alpine`, `EXPECT_LIVE_TESTS=7`, run `47602063479` / `bf648ea`） | 0 | **7 passed**（`NOSUPERUSER` アプリロールの `UPDATE`/`DELETE`/`TRUNCATE` 拒否、欠番後検証、改ざん・削除・別接続からの末尾削除検知すべて通過） |
| `(cd patterns/harness && uv run pip-audit)` | 0 | `No known vulnerabilities found`（`--ignore-vuln` なし） |
| `mise run patterns:check` | 0 | 全 10 レーン（contracts / beeai / llamaindex / pydantic-ai / rag / sse / deep-research / hitl / rate-limit / harness）green |
| `mise run check` | 0 | ルート lint / format / pyright strict / **365 passed, 4 skipped**（`test_security_workflow_lanes.py`・`test_ci_workflows.py`・`test_ci_usage_policy.py`・`test_no_hardcoded_model_ids.py` 全通過、`pyproject.toml` 無変更） |

---

## 2. H-1: Cedar による引数レベル認可 {#h-1}

- **status**: `verified`
- **resolved versions（`patterns/harness/uv.lock`）**: `cedarpy==4.12.2`（`pydantic==2.14.4` / `pydantic-core==2.50.5`）
- **実装・テスト対象**:
  - `patterns/harness/policies/tool_access.cedar`（平文ポリシー、`@id` 付き `permit` / `forbid`）
  - `patterns/harness/policies/schema.cedarschema.json`（型付きスキーマ: `Harness::User`, `Harness::Tool`, `Harness::Action::"invoke_tool"`, `context`: `amount_minor: Long`, `recipient_in_allowlist: Boolean`, `user_role: String`）
  - `patterns/harness/src/patterns_harness/adapters/cedar.py`（`CedarAuthorizer`）
  - `patterns/harness/src/patterns_harness/guards/approval.py`（独立 `ApprovalGate`）
  - `patterns/harness/src/patterns_harness/orchestration/pipeline.py`（`HarnessPipeline`）
  - `patterns/harness/tests/unit/test_cedar_authz.py`（11 passed、PROVE 10/10 + Pipeline PROVE 7/7 + 予約キー上書き・ツール名不一致回帰テスト）
- **閉じるギャップ**: ツール名単位の粗い可否判定やコード内 `if` 分岐だけでは検証しにくい「引数条件（金額・受信者 allowlist・ロール）に対する宣言的 `forbid` 優先認可と型付きスキーマ強制」を平文ポリシーで外部化できることを実証した。
- **検証で分かった実務上の知見**:
  - `cedarpy==4.12.2` は `diagnostics.reasons` に位置 ID（`policy0` 等）を返すため、`cedarpy.policies_to_json_str(policies)` から `@id` アノテーション写像を構築して意味的な DENY 理由を記録した。
  - `principal` / `action` / `resource` は surface-syntax 文字列ではなく dict 形式（`{"type": "...", "id": "..."}`）で渡すことで、ID 内の特殊文字・改行によるパースエラーやインジェクションを構造的に回避できる。
  - `cedarpy.pyi` が `request` / `entities` に bare `dict` を注釈しているため、Pyright strict 上の抑止（`reportUnknownMemberType,reportUnknownVariableType`）は `adapters/cedar.py` の 1 行に局所化した。
- **照合したハブ側制約と解除可否**:
  - **`RECIPIENT_ALLOWLIST`（ハブ受信者許可リスト制約）**: **解除不可（維持）**。Cedar ポリシーの `context.recipient_in_allowlist == false` `forbid` は allowlist 判定を補完するものであり、ハブ側の allowlist 強制を置き換え・緩和しない。
  - **`needsApproval` 承認ゲート（独立 2 ゲート原則）**: **解除不可（維持）**。`HarnessPipeline` で Gate 1（Cedar）と Gate 2（`ApprovalGate`）を直列独立配置し、`human_approved=True` でも Cedar `forbid` をバイパスできないこと、かつ Cedar ALLOW でも `needsApproval` 必須ツールは `pending_approval` で停止することを証明した。
  - **ハブ ADR-0001（アーキテクチャ・スタック境界） / ADR-0011（取り込み採否）**: **解除不可（維持）**。TypeScript 側（`@cedar-policy/cedar-wasm`）の検証は Out of Scope であり、採用言語・配置先は ADR-0011 で決定する。
  - **ハブ ADR-0005（耐久実行 = Inngest、DBOS 非採用）**: **解除不可（維持）**。本検証は DBOS への置換を扱わない。
- **ハブ PR（1 項目 1 PR）チェックリスト**:
  - [ ] `patterns/harness/policies/` や `adapters/cedar.py` をコピーせず、ハブの認可境界に合わせて再実装する（`dependency-policy.md` §8.2）
  - [ ] 金額表現は全層で整数 minor unit（`amount_minor`）へ統一し、浮動小数点の丸め誤差を排除する
  - [ ] `needsApproval` と Cedar 認可の 2 ゲート独立性（人間承認が `forbid` を上書きしない）を回帰テストで固定する
  - [ ] 設計書内の外部事例・CVE 記述を引用する場合は一次情報で再検証する

---

## 3. H-2: 時間窓の累積ガード {#h-2}

- **status**: `verified`
- **resolved versions**: Python 3.14.5 標準ライブラリのみ（新規外部依存なし）
- **実装・テスト対象**:
  - `patterns/harness/src/patterns_harness/guards/cumulative.py`（`CumulativeGuard`, カバレッジ 100%）
  - `patterns/harness/tests/unit/test_cumulative_guard.py`（7 passed、PROVE 10/10 + 同期/非同期混在並行テスト）
- **閉じるギャップ**: 1 回あたりの金額上限・レート制限（回数のみ）では防げない「上限未満の少額呼出を短時間に分割して累積超過させる split-to-evade 攻撃」を `(user_id, tool_name)` の時間窓内 `sum` / `count` 上限で遮断できることを実証した。
- **検証で分かった実務上の知見**:
  - `now: Clock` を既定値なしの必須キーワード引数とし、AST 静的解析テストで `time` モジュール import および `datetime.now` / `datetime.utcnow` 参照が 0 件であることを機械保証した。
  - `HarnessPipeline` 上で `ApprovalGate` が `pending_approval` を返した時点では累積ガードを消費せず、人間承認後の再開時（実行直前）に 1 回だけ消費することで、承認フロー起因の二重カウントを防いだ。
  - 単一プロセス内では `check_and_record_async` が `asyncio.to_thread(self.check_and_record, ...)` 経由で同一の `threading.Lock` 臨界区間（時計読取・剪定・上限判定・追記）を共有し、8 並行スレッド / 8 並行コルーチン / 同期・非同期混在同時到達のいずれでも境界値二重通過が 0 件であることを証明した。
- **照合したハブ側制約と解除可否**:
  - **ハブ ADR-0001 / レート制限（`hub-intake-2026-10.md` H1）**: **解除不可（維持）**。累積ガードは API レート制限の代替ではなく、ツール実行層で金額/回数の累積を補完する独立防御である。
  - **ハブ ADR-0011**: **解除不可（維持）**。本検証はインプロセス原子性までを扱う。ハブが複数ワーカー / 複数プロセスで動作する場合、Redis Lua スクリプトまたは PostgreSQL `SELECT ... FOR UPDATE` による分散原子化が前提条件となる。
- **ハブ PR（1 項目 1 PR）チェックリスト**:
  - [ ] コードをコピーせず、ハブの実行トポロジ（単一プロセスか分散 Redis/PG か）に合わせて原子チェック＆記録を再実装する
  - [ ] `now` 時計注入とシステム時計不使用、拒否呼出の履歴非記録、承認待ち→再開時の二重カウント不在をテストで固定する
  - [ ] 設計書内の外部事例・数値基準は一次情報およびハブのリスク許容度で再確認する

---

## 4. H-3: MCP ツール定義のピン留め {#h-3}

- **status**: `verified`
- **resolved versions**: Python 3.14.5 標準ライブラリのみ（新規外部依存なし）
- **実装・テスト対象**:
  - `patterns/harness/pins/mcp_tools.json`（コミット済み SHA-256 ピン）
  - `patterns/harness/src/patterns_harness/guards/mcp_pin.py`（`compute_tool_pin`, `McpPinVerifier`, カバレッジ 100%）
  - `patterns/harness/src/patterns_harness/adapters/files.py`（`load_pinned_hashes`, カバレッジ 100%）
  - `patterns/harness/tests/unit/test_mcp_pin.py`（6 passed、PROVE 7/7 + NFC 照合衝突・深さ上限テスト）
- **閉じるギャップ**: 外部 MCP サーバが接続後にツール `description` や `inputSchema` をサイレント改変する rug-pull（tool poisoning）に対し、実行前に正規化 SHA-256 をコミット済みピンと定数時間照合して即座にブロックできることを実証した。
- **検証で分かった実務上の知見**:
  - `McpToolDefinition.input_schema`（JSON エイリアス `inputSchema`）を厳格な再帰 `JsonValue` として境界検証し、非有限 `float`（`NaN` / `±Inf`）および非 JSON コレクション（`set`, `bytes`, 任意オブジェクト）をモデル構築時点で拒否した。
  - `1.0 → 1`・`-0.0 → 0` の数値正規化、Unicode NFC 正規化、`sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False` の UTF-8 JSON 化により、表現揺れでは誤検知せず、`description` の 1 文字改変は確実に `hash_mismatch` で遮断できる。
- **照合したハブ側制約と解除可否**:
  - **ハブ ADR-0001 / ADR-0011**: **解除不可（維持）**。ピンファイルは実行時に自動書き換えせず、コードレビューを伴うコミットのみで更新する運用を前提とする。
  - **既存ツール docstring 規約（`hub-intake-2026-10.md` L3）**: **解除不可（維持）**。モデルへ送る `description` を最小化・固定する規約と相互補完する。
- **ハブ PR（1 項目 1 PR）チェックリスト**:
  - [ ] `pins/mcp_tools.json` や `guards/mcp_pin.py` をコピーせず、ハブの MCP ツール登録境界で再実装する
  - [ ] ピン未登録（`unpinned`）・ピン形式不正（`invalid_pin`）・1 文字改変（`hash_mismatch`）の 3 経路すべてが fail-closed であることをテストする
  - [ ] 設計書内の MCP rug-pull CVE / 事例記述は取り込み時に一次情報で再確認する

---

## 5. H-4: ハッシュ連鎖の監査台帳 {#h-4}

- **status**: `verified`（オフライン検証＋PR #65 CI `postgres:17-alpine` 実機 7 テスト全通過、run `47602063479` / `bf648ea`）
- **resolved versions（`patterns/harness/uv.lock`）**: `psycopg==3.3.9`, `psycopg-binary==3.3.9`（`pydantic==2.14.4`）
- **実装・テスト対象**:
  - `patterns/harness/src/patterns_harness/guards/pii.py`（`PiiMasker`, 5 種 PII 二段マスキング＋残留検知, カバレッジ 100%）
  - `patterns/harness/src/patterns_harness/guards/ledger.py`（`compute_row_hash`, `verify_chain`, カバレッジ 100%）
  - `patterns/harness/src/patterns_harness/adapters/checkpoint_store.py`（`FileCheckpointStore`, `fcntl.flock(LOCK_EX)` 原子的単調 checkpoint, カバレッジ 98%）
  - `patterns/harness/src/patterns_harness/adapters/postgres_ledger.py`（`validate_sql_identifier`, `provision_audit_ledger`, `PostgresAuditLedger`, カバレッジ 100%）
  - `patterns/harness/tests/unit/test_pii_masking.py`（5 passed, PROVE 4/4）
  - `patterns/harness/tests/unit/test_audit_ledger_chain.py`（7 passed, PROVE 12/12 + 6/6）
  - `patterns/harness/tests/integration/test_postgres_ledger.py`（実 PostgreSQL 7 テスト、`EXPECT_LIVE_TESTS=7` ガード配線済み）
- **閉じるギャップ**: 監査ログの追記前 PII 漏洩防止（全テキスト列＋再帰的 payload マスキング＋事後スキャン fail-closed）、既存行改ざん・中間削除・並替・末尾削除（独立 `CheckpointStore` 照合）の検知、および DB アプリロールからの `UPDATE` / `DELETE` / `TRUNCATE` 剥奪の形式検証を揃えた。
- **実機テストに関する記録**:
  - 初回の PR #65 CI（run `47600635144`）で実 PostgreSQL 17 に対して 7 テストを実行した際、`LOCK TABLE ... IN EXCLUSIVE MODE` はテーブルの `UPDATE`/`DELETE`/`TRUNCATE` 権限を要求する PostgreSQL 仕様のため、R4.2 で権限剥奪した `INSERT, SELECT` 専用アプリロールで `InsufficientPrivilege` になる実機特有の不具合を捕捉した。
  - トランザクション単位のアドバイザリロック `SELECT pg_advisory_xact_lock(<key>::bigint)`（テーブル名由来の 63-bit 非負ハッシュ、権限不要かつ `COMMIT`/`ROLLBACK` で自動解放、`UNIQUE (prev_hash)` と併用）へ切り替えたコミット `bf648ea` にて、PR #65 CI `.github/workflows/patterns-ci.yml` の `harness` ジョブ（run `47602063479` / job `145932303983`、`postgres:17-alpine`、`EXPECT_LIVE_TESTS=7`）で 7 テストすべて（`NOSUPERUSER NOCREATEDB NOCREATEROLE` アプリロールの `UPDATE`/`DELETE`/`TRUNCATE` `InsufficientPrivilege` 拒否、欠番後検証、改ざん・中間削除・別接続からの末尾削除検知）が通過したことを確認し、本表 status を `verified` へ更新した。
  - ローカルのオフラインユニット検証（SQL 識別子 SQLi/長制限拒否、`psycopg.sql.Composed` 強制、`pg_advisory_xact_lock` 直列化＋`LOCK TABLE ... EXCLUSIVE` 拒否フェイク、PII 残留時 DB 書込 0 回、`COMMIT` 後 checkpoint 保存 loud-fail、破損 checkpoint 時 `checkpoint_unavailable`）および `EXPECT_LIVE_TESTS=7` 空振り緑防止（exit 1）も併せて通過している。
- **照合したハブ側制約と解除可否**:
  - **ハブ single-writer 則（DB 書込は TypeScript 側のみ、R4.4）**: **解除不可（維持）**。本検証はハッシュ連鎖フォーマット・PII マスキング・ロール権限設計の形式検証に限定しており、Python サービスからハブ本番 DB へ書き込む経路は一切作らない。ハブが監査台帳を採用する場合は TypeScript single-writer 側で実装するか、ADR-0011 で明示決定する。なお、本プロトタイプは `COMMIT` 後に `checkpoint_store.save()` を呼ぶ構造のため、複数プロセス同時書込を行う構成では advisory lock 等で `(DB commit + checkpoint save)` 全体を直列化する必要がある（ハブ single-writer 則と整合）。
  - **ハブ ADR-0011 / Out of Scope（MinIO WORM 等）**: **解除不可（維持）**。本番 WORM アーカイブや外部 KMS 署名は本レーンの範囲外であり、ローカル `FileCheckpointStore` は台帳削除境界からの分離検証用アンカーである。
- **ハブ PR（1 項目 1 PR）チェックリスト**:
  - [x] PR CI `patterns-ci.yml` の `harness` ジョブで `postgres:17-alpine` + `EXPECT_LIVE_TESTS=7` 7/7 passed を確認し、本表 H-4 を `verified` へ更新する（run `47602063479` / `bf648ea`）
  - [ ] ハブ ADR-0011 で single-writer 則を維持した実装場所（TypeScript 側 Drizzle/pg 等）を確定した上で、コードをコピーせず再実装する
  - [ ] 本番向け checkpoint 保存先はアプリ DB ロールの削除権限から分離されたストア（別 DB/オブジェクトストレージ等）を選定する

---

## 6. H-5: 層境界テスト {#h-5}

- **status**: `verified`
- **resolved versions（`patterns/harness/uv.lock`）**: `import-linter==2.17`, `grimp==3.20`（dev 依存限定）
- **実装・テスト対象**:
  - `patterns/harness/pyproject.toml`（`[tool.importlinter]` 4 層契約 `orchestration` → `adapters` → `guards` → `domain`, `exhaustive = true`, `exclude_type_checking_imports = false`）
  - `mise.toml`（`patterns:lint` 内で `uv run ruff check . && uv run lint-imports` を実行し `patterns:check` へ統合）
  - `.github/workflows/patterns-ci.yml`（`harness` ジョブの独立ステップ `uv run lint-imports`）
  - `patterns/harness/tests/unit/test_layer_contract.py`（4 passed、PROVE 5/5）
- **閉じるギャップ**: レビュー頼みになりがちなモジュール間の一方向依存（下位層から上位層への逆 import や未分類モジュールの無秩序な追加）を、集約ゲートと CI で機械的に遮断できることを実証した。
- **照合したハブ側制約と解除可否**:
  - **ハブ ADR-0001 / 単一エントリポイント品質ゲート規約**: **解除不可（維持）**。新規チェックは CI だけに直書きせず `mise.toml` の集約ゲートへ組み込む必要がある。
  - **TypeScript / Python マルチレーン構成**: **解除不可（維持）**。`import-linter` は Python サービス（`services/api` 等）向けであり、TypeScript 側の境界強制は別ツール（例: `dependency-cruiser` / ESLint 境界ルール）で検討する。
- **ハブ PR（1 項目 1 PR）チェックリスト**:
  - [ ] `patterns/harness/pyproject.toml` をコピーせず、ハブ `services/api` の実パッケージ構造に合わせて `[tool.importlinter]` 契約を定義する
  - [ ] `mise.toml` の集約 lint/check ゲートと CI の両方へ同一コマンド `uv run lint-imports` を配線する
  - [ ] 隔離コピー上で逆方向 import が非ゼロ終了する回帰テストを同梱する

---

## 7. 依存監査・ガバナンスサマリ（NFR-1 + 憲法依存規約） {#dependency-governance}

### 7.1 新規依存の解決版・配布形態・`pip-audit` 結果

`patterns/harness/uv.lock`（総計 52 packages、CPython 3.14.5）において、ルート `pyproject.toml` および他レーンには一切依存を追加していない（`git diff pyproject.toml` 空）。

| Dependency | 区分 | `uv.lock` 解決版 | 配布形態（wheel / sdist） | install script 許可判断 | `pip-audit` |
|---|---|---|---|---|---|
| `cedarpy` | runtime | `4.12.2` | prebuilt binary wheel（9 wheels, sdist あり） | **wheel 使用のため install script 未実行**。Python 3.14 arm64/x86_64 バイナリ wheel で導入 | 0 件 |
| `psycopg` | runtime | `3.3.9` | pure-Python wheel（1 wheel, sdist あり） | **wheel 使用のため install script 未実行** | 0 件 |
| `psycopg-binary` | runtime (`psycopg[binary]`) | `3.3.9` | prebuilt binary wheel（22 wheels, sdist なし、`libpq` 同梱） | **wheel-only・install script なし** | 0 件 |
| `import-linter` | dev | `2.17` | pure-Python wheel（1 wheel, sdist あり） | **wheel 使用のため install script 未実行**（dev 限定） | 0 件 |
| `grimp` | dev（`import-linter` 推移） | `3.20` | prebuilt binary wheel（46 wheels, sdist あり） | **wheel 使用のため install script 未実行**（dev 限定） | 0 件 |
| `pydantic` / `pydantic-core` | runtime（既存標準） | `2.14.4` / `2.50.5` | wheel（1 / 61 wheels） | **wheel 使用のため install script 未実行** | 0 件 |

- **監査コマンド**: `(cd patterns/harness && uv run pip-audit)` → exit 0 (`No known vulnerabilities found`, `--ignore-vuln` 抑止 0 件)。
- **セキュリティマトリクス登録**: `.github/workflows/security.yml` の `patterns-pip-audit` マトリクスへ `{ lane: harness, dir: patterns/harness }` を登録済み（ルート `tests/unit/test_security_workflow_lanes.py` 通過）。

### 7.2 採用理由・影響レーン・撤退条件（憲法 Additional Constraints）

撤退判断者は承認者 `Fukuchan77` とする。

| Dependency | 既存 library で解けない gap・採用理由 | 影響する lane | 代替案・撤退条件 |
|---|---|---|---|
| `cedarpy` | R1.1 が指定する Cedar ポリシー（型付きスキーマ＋`forbid` 優先）評価エンジンは標準ライブラリや既存依存に存在しない。Rust Cedar 本体直結のバイナリ wheel かつ `py.typed` 完備で決定論評価可能 | `patterns/harness` のみ（ルートおよび他レーン無影響） | 代替: OPA/Rego（`regopy` / sidecar）または TypeScript 側 `@cedar-policy/cedar-wasm`。**撤退条件**: (1) 対象 Python 版向けバイナリ wheel が欠如し sdist ビルドが必須化、(2) 未修正 HIGH/CRITICAL CVE が `pip-audit` で露出し 30 日以内に修正版が出ない、(3) 型付きスキーマ評価 API が fail-closed 要件を満たさない、のいずれかに該当した場合は H-1 を `rejected` として記録し撤退する |
| `psycopg[binary]` | R4.2 が要求する実 PostgreSQL への接続・`REVOKE`/`GRANT` 権限分離検証・`InsufficientPrivilege` 捕捉は標準ライブラリでは不可。3.3+ が Python 3.14 公式対応・`libpq` 同梱 wheel・`py.typed` 完備 | `patterns/harness` のみ（ルートおよび他レーン無影響） | 代替: `asyncpg` または pure-Python `psycopg`（システム `libpq` 併用）。**撤退条件**: (1) 対象 Python 版向け `psycopg-binary` wheel 欠如または `libpq` 由来 HIGH/CRITICAL CVE が未修正のまま残留、(2) R4.4 の判断でハブが TypeScript 側（Drizzle/pg）のみで監査台帳を検証・採用し Python 側 PG 検証が不要になった場合、レーンごと退役させる |
| `import-linter` | R5.1 が指定する Python モジュール間の一方向層依存契約（`layers`, `exhaustive = true`）を Ruff 単体では強制できない | `patterns/harness` のみ（dev 依存限定） | 代替: `tach` または AST ベースの自前 import 検証ユニットテスト。**撤退条件**: Python 3.14+ 構文パース不能または未修正 CVE 発生時は AST ガードテストへ移行する |
