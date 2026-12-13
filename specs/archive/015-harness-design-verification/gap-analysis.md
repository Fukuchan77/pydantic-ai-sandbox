# 015-harness-design-verification — 実装ギャップ分析

## 分析サマリ

- **スコープ**: `patterns/harness/` を独立 `uv` プロジェクト（Python 3.14）として新設し、H-1（Cedar 引数レベル認可）、H-2（時間窓累積ガード）、H-3（MCP ツール定義ピン留め）、H-4（ハッシュ連鎖監査台帳 + PII マスキング + 実 PostgreSQL 権限検証）、H-5（`import-linter` 層境界契約）の 5 項目と `docs/` 取り込み記録（R6）を検証する。
- **既存資産とのギャップ**: 5 項目の中核機能はすべて未実装（🆕）。既存の `patterns/hitl/` はインメモリの `DeferredToolRequests` 承認ゲートと Logfire 構造化監査のみを持ち、`patterns/rate-limit/` は `limits` ベースの HTTP 回数制限（システム時計依存）のみを持つ。
- **前提記述の食い違い（是正済み）**: `specs/015-harness-design-verification/spec.md` の L7・L11 にあった「`patterns/hitl`（DBOS 版）」記述は実コード（インメモリ `InMemorySessionStore`、DBOS は将来課題のみ）および Constitution Principle IV / NFR-3 と食い違っていたが、`/sdd-remediate` で実態と整合する表現へ是正済み（Finding G-1 解消）。
- **リポジトリ横断ガードとの連動**: `patterns/harness/pyproject.toml` を追加すると、`tests/unit/test_security_workflow_lanes.py` が `.github/workflows/security.yml` の `patterns-pip-audit` マトリクス登録を強制する。`mise.toml`・`.github/workflows/patterns-ci.yml`・`security.yml` を同一変更で同期する必要がある。
- **推奨方向**: `patterns/rate-limit/` と同型の **Build new（depth-1 独立検証レーン `patterns/harness/`）** を第一候補とし、`patterns-contracts` は `pytest_live_guard` 用の dev 依存のみに留める（新規契約モデルを `patterns_contracts` に増やさない）。

## 要件別ギャップ表

| 要件 ID | 区分 | 既存コードの現状・根拠 | ギャップ・必要な構築物 |
|---|---|---|---|
| **1.1** Cedar 評価・平文ポリシー | 🆕 Missing | `cedarpy` 未導入。`patterns/harness/` 自体が存在しない | `cedarpy` 導入、型付きスキーマ定義、`patterns/harness/policies/` 配下の平文 `.cedar` ポリシー読込と評価アダプタ |
| **1.2** `forbid` 優先・DENY 理由記録 | 🆕 Missing | 認可エンジン未存在 | `Decision.Deny` / `diagnostics.reasons` を記録する判定モデルと `permit` + `forbid` 共存テスト |
| **1.3** Fail-closed（不正ポリシー/スキーマ/例外） | 🆕 Missing | 認可エンジン未存在 | パース失敗・スキーマ不整合・`cedarpy` 例外・`NoDecision` をすべて DENY へ倒す境界ハンドリングとテスト |
| **1.4** `needsApproval` ゲートとの独立並存 | 🔧 Partially present（参照例あり） | `patterns/hitl/src/patterns_hitl/agent.py:137-155` に `ApprovalRequired` と `_known_recipient` の独立 2 ゲート実例あり。ただし Constitution Principle IV により他レーン import 禁止 | `patterns/harness/` 内に最小の承認ゲート（`needsApproval` 相当）を独立実装し、Cedar 層と承認ゲートが互いを代替しないことをテストで証明 |
| **2.1** 時間窓の累積ガード（合計・回数） | 🆕 Missing | `patterns/rate-limit/src/patterns_rate_limit/limiter.py` は HTTP リクエスト回数のみ計数し、引数金額の累積和（split-to-evade）は未対応 | `(user_id, tool_name)` × 時間窓で `sum`（金額/コスト等）と `count` を同時検証する累積ガード |
| **2.2** `now` callable 注入（システム時計禁止） | 🆕 Missing | `patterns/rate-limit` は `limits` 内部時計依存、`patterns/hitl/src/patterns_hitl/audit.py:114` は `datetime.now(UTC)` 直呼び | `now: Callable[[], datetime]`（または epoch 秒 `Callable[[], float]`）を必須注入とし、内部でシステム時計を呼ばない設計と静的/動的テスト |
| **2.3** 検証と履歴書込の原子性 | 🆕 Missing | 該当コンポーネントなし | `threading.Lock` / `asyncio.Lock` 等の排他境界で判定→書込を単一クリティカルセクション化し、並行呼出レース防止テストを実装 |
| **3.1** MCP ツール定義の正規化 SHA-256 とピン照合 | 🆕 Missing | MCP ツール定義のハッシュ検証機構なし | `name` / `description` / `inputSchema` の正規化 JSON + SHA-256 算出、コミット済みピン JSON 読込、未登録/不一致時のブロック |
| **3.2** `description` 1 文字改変の検知（rug-pull） | 🆕 Missing | 同上 | 1 文字改変でハッシュ変化・ブロックを検証する回帰テスト |
| **4.1** ハッシュ連鎖監査台帳 + 改ざん検証器 | 🆕 Missing | `patterns/hitl/src/patterns_hitl/audit.py` は Logfire 送信のみ（連鎖ハッシュ・DB テーブル・検証器なし） | `prev_hash` + `row_hash` を持つ append-only テーブル設計・追記 API・改変/欠落/並替を検知する検証器 |
| **4.2** アプリ DB ロールの UPDATE/DELETE/TRUNCATE 拒否 | 🆕 Missing | PostgreSQL 統合テスト基盤なし（類似前例は `patterns/rate-limit/tests/integration/test_redis.py` と `.github/workflows/patterns-ci.yml:416-425` の Redis service container） | DDL + 権限分離ロール（`REVOKE UPDATE, DELETE, TRUNCATE` / 最小 `INSERT, SELECT` 付与）と実 PostgreSQL 統合テスト（`HARNESS_PG_URL` + `EXPECT_LIVE_TESTS`） |
| **4.3** PII マスキングと残留時 fail-closed | 🆕 Missing | `patterns/hitl/src/patterns_hitl/audit.py:116-124` は `override_args` のキー名のみ記録する簡易版で、テキスト本文の PII 検出・マスキング・残留拒否は未実装 | PII パターン（メール、電話、クレカ/トークン等）のマスキング処理と、追記前の再スキャンで生パターン残留時に書込拒否する二段構え（fail-closed） |
| **4.4** 形式検証スコープ（ハブ single-writer 不変） | ✅ Satisfied by policy / doc | Constitution Principle 6 および `docs/hub-intake-2026-10.md` の境界に一致 | 実装スコープを形式検証に限定し、R6 記録へ明記 |
| **5.1** `import-linter` 一方向層契約 + 集約ゲート組込 | 🆕 Missing | `mise.toml` / `patterns-ci.yml` に `import-linter` 未登録 | `patterns/harness/pyproject.toml` に `[tool.importlinter]` layers 契約を定義し、`mise.toml` の `patterns:lint`（`patterns:check` 配下）と `patterns-ci.yml` の `harness` ジョブへ組込 |
| **5.2** 逆方向 import 失敗テストケース | 🆕 Missing | 該当テストなし | 一時ディレクトリへ逆方向 import を注入して `lint-imports` が非ゼロ終了することを検証する決定論ユニットテスト |
| **6.1** `docs/` 検証記録（`hub-intake-2026-10.md` 形式） | 🔧 Partially present（形式前例あり） | `docs/hub-intake-2026-10.md`（Evidence ledger・resolved versions・実行コマンド・結果表）と `docs/README.md` 索引が存在 | H-1〜H-5 の検証記録を `docs/hub-intake-2026-12-harness.md`（仮称）へ記載し、`docs/README.md` に索引追加 |
| **6.2** ハブ側制約との照合・解除可否の明記 | 🆕 Missing | 未記載 | 各項目ごとにハブ側制約（single-writer 則、`RECIPIENT_ALLOWLIST`、ADR-0001、ADR-0011 等）と解除可否を記録 |
| **NFR-1** lock 版記録・`pip-audit`・インストールスクリプト判断 | 🔧 Partially present（仕組みあり） | `mise run patterns:audit`・`patterns-ci.yml`・`security.yml` にレーン別 `pip-audit` あり | 新規依存の wheel/sdist・インストールスクリプト有無を `research.md` と `docs/` 記録へ明記し、`pip-audit` 0 件を確認 |
| **NFR-2** 決定論・ネットワーク非依存（R4.2 のみ実 PG） | 🔧 Partially present（仕組みあり） | `patterns/rate-limit/` が `block_network` + `EXPECT_LIVE_TESTS`（`patterns_contracts.pytest_live_guard`）の前例を持つ | ユニットテストは外部ソケット遮断・実 PG なし決定論実行、R4.2 実機テストは `tests/integration/` に隔離し環境変数ゲート + `EXPECT_LIVE_TESTS` を適用 |
| **NFR-3** 独立 `uv` プロジェクト・ルート依存不変 | ✅ Pattern established | `mise.toml:142-251`・`pyproject.toml:190,248`（`patterns` 除外）・Constitution Principle IV | `patterns/harness/` を独立 `uv` プロジェクト（`pyproject.toml` / `uv.lock` / `.python-version`）として構築し、ルート `pyproject.toml` は無変更 |

## 既存コード・運用ガードとの統合課題

1. **【Finding G-1 / MEDIUM — 解消済み】`spec.md` の `patterns/hitl` 前提記述と実コードの不一致**
   - 当初 `specs/015-harness-design-verification/spec.md:7,11` が `patterns/hitl` を「DBOS 版」と記述していたが、実コード（`patterns/hitl/pyproject.toml`、`patterns/hitl/src/patterns_hitl/store.py`、`patterns/hitl/README.md`）はインメモリ `SessionStore` + pydantic-ai v2 `DeferredToolRequests` 実装であり DBOS 依存は未導入。
   - `/sdd-remediate` により `spec.md` L7・L11 を実態および Constitution Principle IV / NFR-3 に合わせて是正済み。
2. **`tests/unit/test_security_workflow_lanes.py` による自動検出ガード**
   - `_discover_uv_lanes()`（L51-60）が `patterns/*/pyproject.toml` を自動走査し、`test_security_yml_matrix_covers_every_uv_lane()`（L97-106）が `.github/workflows/security.yml` の `patterns-pip-audit` マトリクスへの登録を強制する。
   - `patterns/harness/pyproject.toml` 作成と同一変更で `security.yml` へ `{ lane: harness, dir: patterns/harness }` を追加しないと、ルートの `mise run check` が失敗する。
3. **CI ワークフロー契約テストとの整合**
   - `tests/unit/test_ci_workflows.py` が `.github/workflows/*.yml` 内の全 `uses:` 行に 40 桁コミット SHA + `# vX.Y.Z` コメントを要求する。`.github/workflows/patterns-ci.yml` に `harness` ジョブを足す際は既存ジョブと同一の SHA ピンを用いること。
   - `tests/unit/test_ci_usage_policy.py` が `patterns-ci.yml` / `security.yml` の `push:` トリガ追加と `security.yml` への非セキュリティジョブ追加を禁止している。
   - `tests/unit/test_no_hardcoded_model_ids.py` は `patterns/*/src/**/*.py` を自動走査するため、`patterns/harness/src/` にも自動的に適用される。
4. **`patterns/contracts` ドリフトガードへの影響回避**
   - `patterns/contracts/tests/unit/test_contract_drift.py` は `_README_PATHS` で 11 件の契約 README と `patterns_contracts.__all__` の完全一致を検査している。
   - `patterns/harness/` は `patterns/rate-limit/` と同じ検証専用レーンであり、クロスフレームワーク比較契約ではないため、`patterns_contracts` に新規モデルを足さず、`pytest_live_guard` 用の dev 依存（`[tool.uv.sources] patterns-contracts = { path = "../contracts", editable = true }`）としてのみ参照するのが安全である。
5. **オフライン `pytest --cov`（`fail_under = 98`）と実 PostgreSQL 統合テストの両立**
   - `mise run patterns:test` は全レーンで `uv run pytest --cov` をネットワーク・DB なしで実行する（既存兄弟レーンは `fail_under = 98`、`branch = true`）。
   - PostgreSQL 固有の書込・検証アダプタが実 PG テスト（`tests/integration/`）でしか実行されない構造だと、ローカルのオフライン `mise run patterns:test` でカバレッジが 98% を割り込むリスクがある。DB-API 接続プロトコルを薄く抽象化して `tests/unit/` で SQL 構築・連鎖ハッシュ計算・例外変換を 100% カバーしつつ、`tests/integration/` で実 PostgreSQL ロール権限（`UPDATE` / `DELETE` / `TRUNCATE` 拒否）を証明する設計が必須になる。
6. **`tasks.md` / `traceability.md` の既存ドラフトとの整合**
   - `specs/015-harness-design-verification/` には要件フェーズ作成の粗い `tasks.md`（7 項目、`_Boundary:_` / `_Depends:_` 未付与）と `traceability.md` が既に存在する。`plan.md` 確定後の `/sdd-tasks` セグメントで完全なタスク分解へ更新する必要がある。

## 外部依存の一次確認

2026-12-05 時点の一次調査結果（最終確定版・wheel 構成・インストールスクリプト有無は実装時の `uv lock` + `pip-audit` で記録する、NFR-1）:

| 依存パッケージ | 用途 | 確認された状況（Python 3.14 互換・配布形態） | 確認すべきリスク・注意点 |
|---|---|---|---|
| `cedarpy` | H-1 Cedar ポリシー評価 | PyPI で `k9securityio` が配布する Rust Cedar Policy エンジンの Python バインディング。v4.1 以降は Cedar 本体と major.minor 同期。Python 3.10〜3.14 向けバイナリ wheel（Linux x86_64/aarch64、macOS x86_64/aarch64）を提供。`is_authorized(request, policies, entities, schema=...)` → `AuthzResult`（`.decision` / `.allowed` / `.diagnostics.reasons` / `.diagnostics.errors`） | `pyright strict` 向けの完全な型スタブ有無を `uv sync` 後に確認し、型境界を薄いアダプタモジュールに閉じ込める（Constitution Principle 3）。wheel のみでビルドスクリプト不要かを NFR-1 記録で確認 |
| `import-linter` | H-5 一方向層境界テスト | PyPI で配布される pure Python ツール。Python 3.14 構文対応。`pyproject.toml` の `[tool.importlinter]` + `[[tool.importlinter.contracts]]`（`type = "layers"`, `exhaustive = true`）をネイティブサポート。CLI は `lint-imports`（違反時非ゼロ終了） | 公開 Python API は `read_configuration()` のみで、契約チェック自体のプログラム API は非公開。R5.2 の逆方向 import テストは `subprocess.run(["lint-imports", ...])` で CLI 契約を直接叩くのが最も堅牢。dev 依存に限定する |
| `psycopg[binary]` | H-4 実 PostgreSQL 監査台帳 | Psycopg 3.3+ が Python 3.14 を公式サポート。`psycopg-binary` は `libpq` 同梱のバイナリ wheel を提供し、C コンパイラ/ビルドスクリプト不要。標準的な型ヒント (`py.typed`) を持つ | `asyncpg` との比較要（同期 vs 非同期、型厳格性、wheel 配布）。R4.1/4.2 は `psycopg` 同期/非同期どちらでも構成可能だが、`psycopg[binary]>=3.3` の方が型定義とトランザクション制御（`BEGIN` / `LOCK` / DDL 実行）が明快 |
| `pydantic>=2` | 入力/結果/監査モデルの型検証 | ルート・全レーンで採用済み、Python 3.14 対応済み | Constitution Principle 3 の trust boundary 検証に必須 |
| `patterns-contracts` (dev only) | `pytest_live_guard`（`EXPECT_LIVE_TESTS`） | リポジトリ内パス依存 `../contracts`（`patterns/rate-limit/pyproject.toml` と同型） | 契約モデルの追加なし。live PG 統合テストの空振り緑防止のみに使用 |

## 実装アプローチの比較

| アプローチ | 適合度 | コスト | リスク | トレードオフ評価 |
|---|---|---|---|---|
| **案 A: `patterns/hitl/` を拡張（Extend existing）** | ❌ 不適合 | 低〜中 | **高** | `spec.md` NFR-3（「`patterns/harness/` は `patterns/` の他レーンと独立した uv プロジェクト」）および L7（「`patterns/` の他レーンは広げない」）に正面衝突する。`patterns/hitl/` に `cedarpy`・`psycopg`・`import-linter` を混ぜると既存 HITL レーンの依存閉包とカバレッジ境界が汚染される |
| **案 B: `patterns/harness/` を独立検証レーンとして新設（Build new — `patterns/rate-limit/` 同型）** | ✅ **第一候補** | 中 | **低** | NFR-3・Constitution Principle IV に完全適合。`patterns/contracts` へ型を増やさず（`pytest_live_guard` 用の dev 依存のみ）、既存の `test_contract_drift.py` に無影響。`patterns/hitl` の独立 2 ゲート設計（`ApprovalRequired` 相当）を最小構成でレーン内に独立再実装して R1.4 を証明できる。PostgreSQL 統合テストは `patterns/rate-limit/` の Redis service container パターンをそのまま踏襲可能 |
| **案 C: ハイブリッド（`patterns/harness/` 新設 + `patterns_contracts` へハーネス契約を追加）** | ⚠️ 過剰 | 中〜高 | 中 | 共有契約パッケージ `patterns/contracts/` は 3 フレームワーク横断比較または複数レーン共有（Spec 011 `EVAL-GRADERS.md` 則）に限定されている（`tech.md` §11）。H-1〜H-5 は単一検証レーンの実験成果であり、ハブへはコードではなく `docs/` 記録として渡すため、契約昇格の便益がなくドリフト保守コストだけが増える |

**推奨**: **案 B（Build new: depth-1 独立検証レーン `patterns/harness/`）**。ただし `spec.md` L7・L11 の「`patterns/hitl`(DBOS 版)」表記は事実と異なるため、設計確定前に `/sdd-remediate` で是正（または決定確認）することを推奨する。

## 設計フェーズでの深掘り対象

1. **【Finding G-1 の扱い】`spec.md` L7・L11 の `patterns/hitl`（DBOS 表記）と「土台にし」の意味確定**
   - 現行 `patterns/hitl` がインメモリ実装である事実に合わせ、「`patterns/hitl` の停止・承認・再開設計（pydantic-ai v2 `DeferredToolRequests` / 独立 2 ゲート）を参照しつつ、NFR-3 に従い `patterns/harness/` 内に独立実装する」形へ表現を整える必要がある。
2. **H-5 層構造の設計（全 5 項目を収める一方向レイヤ階層）**
   - `import-linter` の `layers` 契約（`exhaustive = true`）が意味ある建築境界になるよう、`patterns_harness` 内のパッケージ階層（例: `orchestration` → `guards` → `adapters` / `ledger` → `domain` あるいは `application` → `policies` / `guards` / `ledger` → `domain`）を明確に定義し、R5.2 の逆方向 import テスト対象を具体化する。
3. **H-1 `cedarpy` スキーマ形式と型安全境界**
   - `cedarpy` の `schema` 引数（JSON 形式 vs `.cedarschema` 文字列）とエラー返却様式（`Decision.NoDecision` / `diagnostics.errors` / 例外送出）を明確化し、`pyright strict` 下で `Any` をアダプタ内へ封じ込めるインターフェースを定める。
4. **H-2 並行原子性の実装方式と決定的レース証明テスト**
   - 同期 (`threading.Lock` + `threading.Barrier`) と非同期 (`asyncio.Lock` + 意図的 yield フック / `asyncio.gather`) のどちら（または両方）のインターフェースを提供するか、および「非原子実装なら確実に壊れる」ことを証明するテスト設計を確定する。
5. **H-4 ハッシュ連鎖の正規化仕様・PII パターン集合・PostgreSQL ロール分離 DDL**
   - `row_hash` の算出対象フィールドと正規化規則（`genesis` ハッシュ、列順序、タイムスタンプ形式、JSONB の正規化）、PII 検出対象（メール・電話・クレカ・シークレット/トークン等）と残留時 fail-closed の二段検査設計、PostgreSQL の管理ロール vs アプリロール（`INSERT, SELECT` のみ、`UPDATE, DELETE, TRUNCATE` 拒否）および同時追記時の直列化戦略（`pg_advisory_xact_lock` または `LOCK TABLE ... IN EXCLUSIVE MODE` による線形チェーン保証）を設計する。
6. **H-5 集約ゲート組込位置の選定**
   - `mise.toml` 内で `patterns:lint` に `uv run lint-imports` を統合するか、専用タスク `patterns:arch` を `patterns:check` の `depends` に追加するか、および `.github/workflows/patterns-ci.yml` の `harness` ジョブ手順との一致を設計する。
7. **R6 検証記録ファイル構成とハブ側制約リスト**
   - `docs/hub-intake-2026-10.md` にならい、H-1〜H-5 を 1 ファイル（例: `docs/hub-intake-2026-12-harness.md`）に Evidence ledger + 項目別セクションとして集約するか、項目別 5 ファイルに分けるかを決定する。
