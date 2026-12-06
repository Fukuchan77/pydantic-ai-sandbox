# Check Phase — 015-harness-design-verification

PDCA Check: `spec.md` / `plan.md` / `tasks.md` の期待値と、実装・品質ゲート・クロスファミリー敵対レビュー（Codex Round 1–3）・エビデンスゲート型セキュリティ監査（Stages 1–5）の実測結果を比較する。
`pdca/plan.md`・`pdca/do.md` は個別ファイル化されていないため、`plan.md`、`tasks.md` の Implementation Notes、`traceability.md`、および `.sdd/reviews/015-harness-design-verification-*` を正本として評価した。

## Expectations vs. Results

| Expectation (from spec/plan/tasks) | Result (measured on `bf648ea`) | Status |
|---|---|---|
| H-1: `cedarpy` + 型付きスキーマ + 平文ポリシーで `forbid` 優先・fail-closed・独立 2 ゲート並存を検証する（R1.1–R1.4） | `cedarpy==4.12.2`（CPython 3.14.5 wheel）で `test_cedar_authz.py` 11 passed。敵対レビューで検出した `arguments` 予約キー上書きおよび `tool.name != request.tool_name` すり替えも TDD Red→Green で封鎖（`a32342f`） | ✅ |
| H-2: 時間窓の累積ガードで split-to-evade 遮断、`now` 必須注入、AST 時計不使用証明、並行原子性を実証する（R2.1–R2.3） | `test_cumulative_guard.py` 7 passed、`guards/cumulative.py` 100%。敵対レビューで検出した同期/非同期混在 TOCTOU レースとロック外時計読取を `asyncio.to_thread(self.check_and_record, ...)` 統一で解消（`a32342f`） | ✅ |
| H-3: MCP ツール定義の正規化 SHA-256 ピン留めと 1 文字改変 rug-pull 検知を実装する（R3.1–R3.2） | `test_mcp_pin.py` 6 passed、`guards/mcp_pin.py` 100%。Round 2 レビューで検出した `inputSchema` 内 NFC キー衝突によるサイレント上書きと深さ上限を fail-closed 化（`a32342f`, `dafa5c5`） | ✅ |
| H-4: 二段 PII マスキング・ハッシュ連鎖・独立 `FileCheckpointStore`・実 PostgreSQL ロール権限分離を検証する（R4.1–R4.4） | オフライン検証（`test_pii_masking.py` 5 passed / 100%、`test_audit_ledger_chain.py` 7 passed、`FileCheckpointStore` 読取専用ロック・`OSError -> CheckpointError`、`EXPECT_LIVE_TESTS=7` 空振り緑防止 exit 1）に加え、PR #65 CI `patterns-ci/harness`（run `47602063479` / `bf648ea`, `postgres:17-alpine`, `EXPECT_LIVE_TESTS=7`）で実機 7 テスト全通過。`LOCK TABLE ... IN EXCLUSIVE MODE` の権限要件も実機で捕捉し `pg_advisory_xact_lock` へ置換済み（`bf648ea`） | ✅ |
| H-5: `import-linter` 4 層一方向契約を集約ゲート・CI に統合し、逆方向 import 失敗を証明する（R5.1–R5.2） | `uv run lint-imports`（17 files / 25 dependencies, `One-way harness layer hierarchy KEPT`）を `mise run patterns:lint` と `patterns-ci.yml` に配線、`test_layer_contract.py` 4 passed | ✅ |
| R6: `docs/hub-intake-2026-10.md` 形式で H-1〜H-5 検証記録とハブ側制約照合を残す（R6.1–R6.2） | `docs/hub-intake-2026-12-harness.md` と `docs/README.md` 索引を整備。テスト件数・所在帰属も Round 2 指摘を反映して同期済み（`dafa5c5`） | ✅ |
| NFR-1〜NFR-3: `pip-audit` 0 件、決定論・非ネットワークテスト、ルート依存無変更の独立 `uv` レーン | `patterns/harness` `uv run pip-audit` 0 件、`block_network` 実効確認、`git diff main...HEAD -- pyproject.toml` 空、`.github/workflows/security.yml` マトリクス登録済み | ✅ |

## Test & Quality Outcomes

- **Root aggregate gate**: `mise run check` — **365 passed, 4 skipped**、Ruff lint/format clean（72 files）、Pyright strict **0 errors / 0 warnings**。
- **Root coverage gate**: `mise run cov` — **98.51%**（`fail_under = 98` 維持）。
- **Patterns aggregate gate**: `mise run patterns:check` — 全 10 レーン green（`contracts`, `beeai`, `llamaindex`, `pydantic-ai`, `rag`, `sse`, `deep-research`, `hitl`, `rate-limit`, `harness`）。
- **Harness lane details (`patterns/harness/`)**:
  - `uv run ruff check .` / `uv run ruff format --check .` — clean（29 files）
  - `uv run lint-imports` — `Analyzed 17 files, 25 dependencies. One-way harness layer hierarchy KEPT`
  - `uv run pyright` — `0 errors, 0 warnings, 0 informations`（strict, Python 3.14）
  - `uv run pytest tests/unit --cov` — **51 passed**、総カバレッジ **99.51%**（`fail_under = 98`, `branch = true`）
  - PR #65 CI `patterns-ci/harness`（run `47602063479` / `bf648ea`）— **`pytest integration (live PostgreSQL, EXPECT_LIVE_TESTS=7)` 7/7 passed** + 全ステップ緑
  - `uv run pip-audit` — **0 known vulnerabilities**（なお `mise run patterns:audit` 全体実行時は既設の無関係レーン `patterns/contracts` の `filelock 4.2.4` CVE で停止するため、別タスクで依存更新が必要）
- **Cross-family adversarial review (Codex)** & **Security audit (Stages 1–5)**:
  - Codex Round 1 (`7ef2165`): `REJECT`（3 HIGH）→ 全 3 件を TDD Red で再現し修正（`a32342f`）
  - Security Audit (`7ef2165`): 1 HIGH, 2 MEDIUM, 2 LOW, 6 Dismissed（Codex Round 1 の全 3 件に独立収束＋2 LOW・Hardening Notes 抽出）
  - Codex Round 2 (`a32342f`): `REQUEST_CHANGES`（1 HIGH, 1 LOW）→ 両件を TDD Red で再現し修正（`dafa5c5`）
  - Codex Round 3 (`dafa5c5`): **`APPROVE`**（指摘 0 件）

## Requirements Coverage

- Traceability: **17/17 functional requirements + 3/3 NFRs mapped (100%)**（`specs/015-harness-design-verification/traceability.md`）。
- Unmapped requirements: なし。
- Orphan tasks: なし。
- Conditional item: なし。REQ-011（実 PostgreSQL 7 テスト、`EXPECT_LIVE_TESTS=7`）も PR #65 CI `patterns-ci/harness`（run `47602063479` / `bf648ea`, `postgres:17-alpine`）で全通過を確認し、H-1〜H-5 全 5 項目が `verified` となった。

## Issues Encountered (Post-Implementation Validation)

| Issue | Severity | Root Cause | Resolution |
|---|---|---|---|
| Cedar コンテキスト予約キー上書き（`adapters/cedar.py:42-47`） | HIGH | `{"amount_minor": ..., "user_role": ..., **request.arguments}` で呼び出し側引数を後置展開したため、高権限ロールや少額へ上書きして `forbid` を回避できた | `ToolCallRequest` モデルバリデータで `RESERVED_CEDAR_CONTEXT_KEYS` を拒否し、`CedarAuthorizer` でも防御的に fail-closed 検査＋正規フィールド後置を強制（`a32342f`） |
| `HarnessPipeline` のツール名未結合（`orchestration/pipeline.py:76`） | HIGH / MEDIUM | `pin_verifier.verify(tool)` は `tool.name` を検証する一方、後続ゲートが別入力の `request.tool_name` をそのまま使用していた | NFC 正規化後の `tool.name == request.tool_name` を fail-closed 検証（`reason="tool_name_mismatch"`）し、後続ゲートを単一の検証済み正規ツール名へ統一（`a32342f`） |
| `CumulativeGuard` の同期/非同期 TOCTOU レース（`guards/cumulative.py:120`） | HIGH / MEDIUM | `check_and_record_async` が `_lock` 解放後に `await asyncio.sleep(0)` を挟んでから無条件追記しており、同期 `check_and_record` が割り込めた（加えて時計読取もロック外） | 時計読取を `with self._lock:` 内へ移し、`check_and_record_async` を `asyncio.to_thread(self.check_and_record, ...)` へ委譲して単一臨界区間を共有（`a32342f`） |
| `_canonicalize_json` の NFC キー衝突サイレント上書き（`guards/mcp_pin.py:39`） | HIGH | dict 内包表記が NFD/NFC 同一キーを黙って上書きするため、`inputSchema` へ追加されたキーがハッシュから脱落した | `_canonicalize_dict` で正規化済みキー重複を検知し `ValueError` で fail-closed 化、併せてネスト深さ上限 64 とピン辞書 NFC 衝突検知を追加（`a32342f`, `dafa5c5`） |
| `FileCheckpointStore.load()` のロック `OSError` 漏れ・書込モード開封 | Hardening | `.lock` 開封を `try/except OSError` 外で `"a+"` 実行しており、読取専用マウントや異常ロックファイルで `CheckpointError` へ変換されなかった | `"r"` モードでの `LOCK_SH` 取得と `OSError -> CheckpointError` ラップを実装（`a32342f`） |
| `docs/hub-intake-2026-12-harness.md` H-3 行のテスト帰属誤記 | LOW | `tool_name_mismatch` 回帰テストの所在を `test_mcp_pin.py` と誤記（実態は `test_cedar_authz.py`） | Evidence ledger の記述を実テスト所在へ一致させた（`dafa5c5`） |
| `PostgresAuditLedger.append` の `COMMIT` と `checkpoint_store.save` 間ロック空白 | LOW | DB トランザクション確定後に外部ファイルロックを取得するため、複数同時書込環境では順序逆転による `CheckpointRegressionError` が起き得る | ハブ single-writer 則（ADR-0011）との整合および複数ライター時の advisory lock 要件を `docs/hub-intake-2026-12-harness.md` §5 に明記（`a32342f`） |
| 実 PostgreSQL 17 での `LOCK TABLE ... IN EXCLUSIVE MODE` 権限拒否（`adapters/postgres_ledger.py:115`） | HIGH（実機 CI 検出） | PostgreSQL では `EXCLUSIVE` テーブルロック取得に `UPDATE`/`DELETE`/`TRUNCATE` 権限が必要であり、R4.2 で権限剥奪した `INSERT, SELECT` 専用アプリロールでは `InsufficientPrivilege` になる（オフラインフェイクでは再現されていなかった） | `SELECT pg_advisory_xact_lock(<key>::bigint)` へ切り替え、オフラインフェイクでも `LOCK TABLE ... EXCLUSIVE` を拒否するよう強化（`bf648ea`）。PR #65 CI run `47602063479` で実機 7/7 passed を確認 |

## Overall Assessment

- **Success Rating**: ⭐⭐⭐⭐⭐ (5/5) — 実装完了後のクロスファミリー敵対レビュー・独立セキュリティ監査で 4 件の境界欠陥を封鎖し、さらに PR CI の実 PostgreSQL 17 実行でオフラインフェイクが見落とした `EXCLUSIVE` ロック権限仕様も捕捉・修正して H-1〜H-5 全 5 項目を `verified` へ到達させた。
- **Production / PR Readiness**: **Ready to merge**（既設 9 レーンの `filelock 4.2.4` CVE は別 PR で `main` へリフレッシュした上で PR #65 をリベース/マージする）。
