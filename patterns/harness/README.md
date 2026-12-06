# patterns/harness — Agentic AI ハーネス設計検証レーン

Spec `015-harness-design-verification` に基づき、Agentic AI ハーネス設計書の 5 項目（H-1〜H-5）を独立 `uv` プロジェクト（Python 3.14、パッケージ名 `patterns_harness`）として検証するレーン。ルート `pyproject.toml` や他レーン（`patterns/hitl/` 等）へ依存・コード共有を持ち込まない（Constitution Principle IV / NFR-3）。

## 検証対象（H-1〜H-5）

- **H-1**: Cedar (`cedarpy`) による引数レベル認可（平文ポリシー `policies/`、型付きスキーマ、`forbid` 優先、fail-closed、`needsApproval` 承認ゲートとの独立 2 ゲート並存）
- **H-2**: 時間窓の累積ガード（`now` callable 注入、システム時計不使用、単一ロック原子性による split-to-evade 遮断）
- **H-3**: MCP ツール定義のピン留め（`name` / `description` / `inputSchema` の正規化 JSON SHA-256、未登録・1 文字改変 rug-pull ブロック）
- **H-4**: ハッシュ連鎖の監査台帳（二段 PII マスキング＋残留時 fail-closed、独立 `FileCheckpointStore`、実 PostgreSQL アプリロール `UPDATE`/`DELETE`/`TRUNCATE` 拒否）
- **H-5**: `import-linter` による一方向 4 層契約（`orchestration` → `adapters` → `guards` → `domain`、`exhaustive = true`）

## 4 層アーキテクチャ

```text
orchestration  (パイプライン合成・独立 2 ゲート制御)
      ↓
adapters       (cedarpy / psycopg / ファイル I/O / CheckpointStore)
      ↓
guards         (累積ガード / MCP ピン / PII マスキング / ハッシュ連鎖 / 承認判定)
      ↓
domain         (厳格 Pydantic モデル / Protocol / 定数 / 例外)
```

`patterns_harness/__init__.py` は下位層からの再エクスポートを行わず（`__all__ = []`）、層境界を迂回する推移的 import を防止する。

## 実行手順

### セットアップ・品質ゲート（オフライン）

```bash
# レーン依存の同期
mise run patterns:setup

# 全レーン品質ゲート（patterns/harness では ruff + lint-imports + format + pyright + tests/unit --cov）
mise run patterns:check

# レーン個別反復
(cd patterns/harness && uv run ruff check . && uv run lint-imports)
(cd patterns/harness && uv run pyright)
(cd patterns/harness && uv run pytest tests/unit --cov)
(cd patterns/harness && uv run pip-audit)
```

### 実 PostgreSQL 統合テスト（R4.2）

`tests/integration/test_postgres_ledger.py` は `HARNESS_PG_URL` 未設定時は skip する。実 PostgreSQL（例: `postgres:17-alpine`）へ接続して 7 件すべてのライブテストを実行する場合は以下を使用する（`EXPECT_LIVE_TESTS=7` により空振り緑を防止）:

```bash
HARNESS_PG_URL=postgresql://postgres:postgres@localhost:5432/harness_test \
  mise run patterns:test:integration:harness
```
