# Act Phase — 015-harness-design-verification

PDCA Act: 実装後のクロスファミリー敵対レビュー（Codex Round 1–3）およびエビデンスゲート型セキュリティ監査（Stages 1–5）から得られた再利用可能な防御パターンと検証プロセス改善を形式化する。

## Check Phase Summary

- **Overall Result**: 全品質ゲート green（root `mise run check` 365 passed / 98.51%、`mise run patterns:check` 全 10 レーン green、`patterns/harness` 51 passed / 99.50% / `lint-imports` KEPT / `pip-audit` 0 件）、Codex Round 3 **`APPROVE`**（指摘 0 件）。
- **Key Achievement**: 99.48% のユニットテストカバレッジを通過していた実装に対し、独立 2 系統レビュー（Codex + 独立セキュリティトリアージ）を適用することで、4 件の実セキュリティ欠陥（Cedar コンテキスト上書き・パイプラインツール名未結合・同期/非同期 TOCTOU・`inputSchema` NFC キー衝突）を PR 前に発見・TDD Red→Green で封鎖した。
- **Key Remaining Gate**: ローカル環境に PostgreSQL / Docker デーモンが無いため、H-4 実機 7 テスト（R4.2, `EXPECT_LIVE_TESTS=7`）は PR CI `.github/workflows/patterns-ci.yml`（`postgres:17-alpine`）での緑化確認待ち（`proposed` を維持）。

## Outcome

**Success (ready for PR CI live-PostgreSQL verification)**

- `patterns/harness/` 検証レーン実装および H-1/H-2/H-3/H-5: **verified / PR ready**
- H-4 実 PostgreSQL 権限分離（R4.2）: **CI verification pending**（PR 作成後に `postgres:17-alpine` 7/7 passed で `verified` へ昇格）

## Success Pattern

### Pattern: Cross-Gate Subject Binding & Untrusted Context Isolation

- **Context**: 複数の防御ゲート（ピン検証・ポリシー認可・承認・累積ガード・監査）を直列合成し、LLM や外部 MCP サーバ由来の構造化入力を評価するハーネス／セキュリティ境界全般。
- **Problem**: 個別の防御コンポーネントが 99%+ の単体テストカバレッジで緑であっても、(1) 呼び出し側 dict を信頼済みフィールドの後へ `**kwargs` 展開すると認可コンテキストを上書きされる、(2) 複数入力オブジェクト（例: `McpToolDefinition` と `ToolCallRequest`）間の識別子結合を忘れると前段ゲートをすり替えられる、(3) 同期/非同期 API が異なるロックや `await` 境界を持つと混在並行で TOCTOU レースが起きる、(4) Unicode 正規化を dict 内包表記で行うと衝突キーが黙って脱落する。
- **Solution**:
  1. **Context Isolation (2 層防御)**: ドメインモデル側で予約コンテキストキーを拒否した上で、アダプタ側も untrusted dict を先頭展開・正規フィールドを最後置＋明示的 fail-closed 検査を行う。
  2. **Single Canonical Subject Binding**: パイプライン入口で外部メタデータとリクエスト間の主体（`tool.name == request.tool_name`, NFC 正規化）を照合し、不一致は即座に fail-closed 拒否、一致後は単一の検証済み正規リクエストだけを全後続ゲートへ流す。
  3. **Unified Sync/Async Critical Section**: 状態更新を伴うガードは同期実装の単一ロック臨界区間（時計読取を含む）を唯一の正本とし、非同期版は `asyncio.to_thread` 等で同一臨界区間へ委譲して `await` によるロック解放ギャップを作らない。
  4. **Collision-Aware Canonicalization**: NFC 正規化やキー変換を行う際は内包表記での暗黙上書きを禁止し、重複キーを検出した時点で `ValueError` により fail-closed 拒否する。
- **Saved to**: `.sdd/patterns/harness-cross-gate-binding-and-context-isolation.md`
- **Reusability Score**: High（ハブ `vaz-agentic-ai-next` の H-1/H-2/H-3/H-4 取り込み PR すべてへ直接適用可能）

## Learnings → Rules Mapping

| Learning | Candidate rule / checklist update |
|---|---|
| 高カバレッジ（99%+）の自己テストは「結合境界の欠落」や「攻撃者視点の入力衝突」を見落とす | セキュリティ境界を含む spec では、実装完了後・PR 前に必ずクロスファミリー敵対レビュー（`codex-review`）＋独立セキュリティトリアージ（`security-audit`）を 1 セット実行する |
| untrusted dict を信頼済み辞書へマージする際の展開順序は直接的な認可バイパス面になる | セキュリティレビュー項目に「`{authoritative, **untrusted}` パターンの禁止（常に `{**untrusted, authoritative}` ＋予約キー明示拒否）」を追加 |
| 同期・非同期の両 API を提供する状態ガードは、個別テストだけでは混在レースを検知できない | 並行原子性テストは「スレッド群」「コルーチン群」に加えて「同期＋非同期混在同時到達」を必須ケースにする |
| Unicode 正規化（NFC/NFD）を伴う JSON 正規化は dict 内包表記のサイレント上書きを招く | 正規化キー生成時は必ず重複キー検出＋fail-closed 拒否を実装し、ネストオブジェクトでの衝突回帰テストを同梱する |
| 仕様完了（`spec.json` `phase: "completed"`）後にレビューで修正が入る場合がある | 完了後の修正コミットも `traceability.md` と `docs/hub-intake-*.md` へ必ず同期し、テスト件数・所在帰属のドリフトを残さない |

## Process Improvements

- **Ship ゲートの順序固定**: `tasks.md` 全 `[x]` → `codex-review` + `security-audit` → 全 HIGH/MEDIUM 修正 & Round N `APPROVE` → `traceability.md` / evidence ledger 最終同期 → `pdca/check.md`・`act.md` 作成 → push & PR。実装直後に `phase: "completed"` にする前に敵対レビューを挟むことで、文書の手戻りを減らせる。
- **既設レーン監査の切り分け**: `mise run patterns:audit` が別レーン（`patterns/contracts` の `filelock 4.2.4`）の既知 CVE で先頭停止した場合でも、対象レーン単体（`cd patterns/harness && uv run pip-audit`）の実測結果と既設レーンの課題を分離記録し、別 PR で依存リフレッシュを行う。

## Next Actions

1. **Immediate (PR & H-4 CI 検証)**: `feat/015-harness-design-verification` を push して PR を作成し、`.github/workflows/patterns-ci.yml` の `harness` ジョブ（`postgres:17-alpine` + `EXPECT_LIVE_TESTS=7`）で実 PostgreSQL 7 テスト全通過を確認する。
2. **Post-CI Update**: PR CI 緑化後、`docs/hub-intake-2026-12-harness.md` の H-4 status を `proposed` → `verified` へ更新し、CI 実行ログを根拠として追記する。
3. **Separate Maintenance**: `patterns/contracts` の `filelock 4.2.4` CVE（30 件、`4.3.0` で修正済み）を別タスク（`/dependency-security-refresh` 等）で更新し、`mise run patterns:audit` 全レーン緑を回復する。
4. **Hub Intake (`vaz-agentic-ai-next`)**: ADR-0011 承認後、`docs/dependency-policy.md` §8.2 に従い H-1〜H-5 を 1 項目 1 PR でハブ側へ再実装する（`.sdd/patterns/harness-cross-gate-binding-and-context-isolation.md` の 4 原則を各 PR チェックリストへ引き継ぐ）。
