# SECURITY-NOTES — patterns/ レーン

検証日: 2026-06-11（Web 一次情報）

## CVE 根拠と依存フロア

| CVE | 対象 | 状態 | 本リポジトリの対応 |
|---|---|---|---|
| CVE-2026-25580 | pydantic-ai < 1.56.0 — URL ダウンロードの SSRF（クラウドメタデータ窃取） | 修正済 v1.56.0（GHSA-2jrp-274c-jhv3） | pydantic-ai は v2 系（root/frameworks `>=2.3.0`、HITL `>=2.9.0`）を採用 — いずれも v1.56.0 修正の**後継**であり影響なし。**HITL レーン**は加えて `/resume` スキーマで `message_history` のクライアント供給を遮断し（R4）、本 CVE の攻撃経路（信頼できない履歴の注入）を設計面でも閉じる |
| CVE-2026-46678 | pydantic-ai 1.56.0–1.98.x — IPv4-mapped IPv6 等でブロックリスト迂回（前項の不完全修正） | 修正済 v1.99.0（GHSA-cqp8-fcvh-x7r3） | 同上（v2 系はいずれも影響なし）。**1.x を併用する場合は `>=1.99.0` 必須**。**HITL レーン**は URL 取得ツールを持たないため本 CVE の攻撃面は未発火だが、将来ツール追加時は `safe_download`（IPv6 遷移形式の埋め込み IPv4 検査込み）経由を必須化し `allow-local` 等のバイパスを禁止する方針を README に明記 |
| CVE-2026-61437 | pydantic-ai Web UI < 1.51.0 — パストラバーサル → Stored XSS | 修正済 v1.51.0 | 本リポジトリはいずれのレーンも pydantic-ai の Web UI 機能（`ui` extra 等）を採用していないため非依存。採用する場合は `>=1.51.0` フロアを必須ゲートとする |
| CVE-2025-1793 | llama-index-core <=0.12.21 のベクトルストア統合 8 種 — SQL インジェクション | 修正済 v0.12.28 | RAG レーンは **in-memory `SimpleVectorStore` 既定のみ**を能動的に明示構築し、脆弱な外部ベクタ DB 統合 8 種を**混入させない**（`indexing.py` で `isinstance` 固定・上流既定変化を回帰検知）。外部ベクタストア採用時は `>=0.12.28` フロアを必須ゲートとする |
| CVE-2025-1752 | llama-index-readers-web <=0.3.5 — KnowledgeBaseWebReader の無制限再帰 DoS | 修正済 0.3.6 | **非依存**。採用時は `llama-index-readers-web>=0.3.6` フロア + max_depth 制御を必須とする |
| CVE-2024-50050 | llama-stack <0.0.41 — pyzmq/pickle 経由のデシリアライズ RCE | 修正済 v0.0.41 | **llama-stack は採用禁止**（本パターン集に不要。導入提案は本ノートの更新を伴うこと） |

運用: 各レーンの uv.lock に対し `mise run patterns:audit`（pip-audit）を
ローカル/CI（patterns-ci.yml）で実行。dependabot が3レーンを週次監視
（pydantic-ai / beeai-framework は個別 PR 化）。

## pydantic-ai-slim 同時実行リーク（GHSA-6fqq-452j-qhrp）の修正（2026-10-10 依存セキュリティ監査）

`osv-scanner scan source -r .`（OSV.dev データベース、pip-audit の PyPI Advisory DB
とは別経路）が、pip-audit では検知されなかった **GHSA-6fqq-452j-qhrp /
CVE-2026-107286**（CVSS 7.5 High, CWE-772 Missing Release of Resource）を
`pydantic-ai-slim` 2.52.0 に対して報告した。

**原因**: `ConcurrencyLimitedModel` / `limit_model_concurrency` が内部で使う
`anyio.CapacityLimiter` のスロット解放が、ストリーミング中の早期終了
（consumer 側の例外・キャンセル・`stream_text()` の既定デバウンスでの通常消費
を含む）でクロスタスク解放に失敗し、スロットがリークする。ストリーム→切断を
繰り返すと同時実行スロットが枯渇し DoS に至る。エージェントレベルの
`max_concurrency` や非ストリーミング呼び出しは影響を受けない。**修正版 2.53.0**。

**影響レーン**: `patterns/deep-research`・`patterns/frameworks/pydantic-ai`・
`patterns/hitl`・`patterns/sse` の4レーンすべてが `pydantic-ai-slim[openai]>=2.52.0`
という開いた下限（厳密ピンではない）を `pyproject.toml` に宣言していたため、
`pyproject.toml` の変更は不要で `uv lock --upgrade-package pydantic-ai-slim`
によるロックファイル更新のみで修正可能と判定した（Clear fix）。

**適用**: 4レーンそれぞれで `uv lock --upgrade-package pydantic-ai-slim` を実行し、
いずれも `pydantic-ai-slim`/`pydantic-graph` 2.52.0 → **2.55.0**（修正版 2.53.0 超）、
推移的な `openai` 3.22.1 → 3.28.0 の更新で解決した。

**検証**: `mise run patterns:check`（全9レーンの lint/format/typecheck/test）が
exit 0 で green（4レーン分の該当テスト: pydantic-ai 69 passed/6 skipped、
sse 39 passed/1 skipped、deep-research 68 passed/1 skipped、hitl 73 passed/2 skipped）。
再実行した `mise run patterns:audit`（pip-audit）と `osv-scanner scan source -r .`
のいずれも GHSA-6fqq-452j-qhrp は非検出で、新規に導入された脆弱性もなし
（残る検出は既存の抑止対象である json-repair GHSA-xf7x-x43h-rpqh と
nltk PYSEC-2026-3740/GHSA-8mgp-746c-j5xp の2件のみ、いずれも変更なし）。

## fix 未提供アドバイザリの運用（Runbook）

nltk / **PYSEC-2026-597**（`nltk/data.py` の `_UNSAFE_NO_PROTOCOL_RE` がパーセントエンコード
されたパストラバーサルを検査しない不完全修正。2026-07 に登録、`fixed_in` 空のため daily
pip-audit cron が連続 red 化した）が実際に起きた運用上の教訓を、fix 未提供アドバイザリへの
標準手順として固定する。

1. **(a) 修正版の不在確認**: advisory の `fixed_in` が空、または upstream リリースが存在しない
   ことを pip-audit の出力・PyPI/GHSA と照合して確認する。
2. **(b) 影響レーンでの悪用可能性評価**: 脆弱コードパスが対象レーンから到達可能か（直接依存か
   推移的依存か、当該機能を実際に使用しているか）を評価する。到達不能なら抑止は不要（受容記録のみ）。
3. **(c) レーン限定の抑止**: (b) の評価により抑止が正当化される場合のみ、当該レーンの
   `pip-audit` 呼出（`mise.toml` の `patterns:audit` タスク内、レーン別の
   `(cd patterns/<lane> && uv run pip-audit)` 行）へ**レーン限定**で `--ignore-vuln <ID>` を
   追加する。追加時は**期限コメント（見直し日）**と**追跡 issue への参照**をコード上に明記する。
4. **(d) 修正着地で即撤去**: upstream が修正版を公開した時点で、依存を該当バージョンへ
   バンプし `--ignore-vuln` エントリを**即座に削除**する。

**禁止事項**: 期限コメント・追跡 issue 参照を伴わない抑止エントリは**禁止**する。
`--ignore-vuln` は常に「いつまで」「どこで追跡するか」が併記された一時措置でなければならず、
恒久的な silent suppression として残してはならない。

**実例（2026-07）**: nltk 3.9.4（`patterns/rag` / `patterns/frameworks/llamaindex` の推移的
依存）に PYSEC-2026-597 が登録され daily cron が連続 red 化した。本件は upstream 修正
（nltk 3.10.0）が既に存在したため上記手順 (c) の抑止は不要と判断し、
`uv lock --upgrade-package nltk` で 3.9.4 → 3.10.0 へ更新して解消した
（詳細: agentic-ai-design-v2-review.md §C-2/C-3）。
抑止が実際に必要になった場合の具体的な適用面は `mise.toml` の `patterns:audit` タスクにおける
レーン別 `pip-audit` 呼出行である。

**実例（2026-07 抑止適用 → 2026-08 not affected へ格上げ）**: json-repair
（`patterns/frameworks/beeai` の beeai-framework 推移的依存）に **GHSA-xf7x-x43h-rpqh**
（宣言範囲 < 0.60.1、循環 `$ref` スキーマによる無限ループ DoS、CWE-835 / CVSS 7.5）が登録された。

手順 (b) の再評価により、本レーンは「到達性が低い」ではなく**脆弱コードが存在しない
（not affected）**と確定した。根拠:

- 脆弱モジュール `src/json_repair/schema_repair.py` は upstream commit `9a27d7c8`
  （2026-02-03, "Prepare 0.56.0-alpha.1"）で**新規追加**された。タグ実測で `v0.52.5` /
  `v0.55.2` に**不在**、`v0.56.0` 以降に存在。修正版 wheel（0.60.1）との差分は循環
  `$ref` 検出（`seen_schema_ids`）の追加のみで、**`v0.60.0` にはまだ入っていない**
  （実測: `schema_repair.py` あり・循環検出なし）。よって真の脆弱範囲は
  **0.56.0–0.60.0** であり、advisory の `< 0.60.1` は下限（`>= 0.56.0`）が欠落した
  **過大申告**である。
- 本レーンのロック版は **0.39.1**（2025-02）。パッケージ内の全 `.py` に文字列 `schema` が
  **0 件**で、`loads()` のシグネチャは `(json_str, skip_json_loads, logging)` ——
  脆弱 API を呼ぶ引数自体が存在しない。
- beeai-framework 側の利用箇所も `json_repair.loads(input)` の 1 点のみ
  （`beeai_framework/backend/utils.py:106`）で、JSON Schema を渡さない。

さらに本件は**恒久的に安全**である: beeai-framework は `==0.1.39` 厳密ピン
（`json-repair>=0.39.0,<0.40.0`）で、最新 0.1.82 でも `json-repair>=0.52.5,<0.53.0`
（upstream 制約実測 2026-08-02）。許容されうる全バージョンが脆弱範囲 0.56.0 の**下側**に
収まるため、beeai-framework をどのリリースへ上げても脆弱コードは入らない。

それでも手順 (c) のレーン限定抑止を**維持する**: pip-audit は到達性ではなく advisory の
宣言範囲で照合するため、抑止なしでは daily cron が red 化し続ける。適用面は
`mise.toml`（`patterns:audit`）・`patterns-ci.yml`（lane matrix）・`security.yml`
（patterns-pip-audit matrix）の beeai 呼出のみ `--ignore-vuln GHSA-xf7x-x43h-rpqh`。

**撤去条件の訂正**: 旧記述の「beeai-framework が `json-repair>=0.60.1` を許容した時点」は
判定基準として誤りであり（上記の通り恒久的に満たされない見込み）、無期限の期限延長を招く。
正しい再評価トリガは「`json-repair` のロック版が **0.56.0–0.60.0** に入った場合」であり、
その時に限り手順 (d) の対応（0.60.1 以上へのバンプ）が必要になる。見直し期限 2026-10-14、
追跡は issue #30。なお、この抑止は「脆弱コード不在」を根拠とする点で、リスク受容型の
抑止（手順 (b) が「到達不能なら抑止は不要」と述べる想定）とは性質が異なる例である。

このトリガは散文だけに頼らず、
`patterns/frameworks/beeai/tests/unit/test_json_repair_vuln_window.py` が
レーンの `uv.lock` から実際にロックされた json-repair バージョンを読み、
`0.56.0` 未満であることを機械的に assert する形で固定されている。将来ロック版が
脆弱範囲 0.56.0–0.60.0 に入った場合、この抑止のレビューを待たずレーンの pytest が
即座に red 化する。

**再検証（2026-09-19 依存更新）**: 期限 2026-10-14 は未到来。`uv lock --upgrade` 後も
beeai レーンのロック版は **0.39.1** のまま（`beeai-framework==0.1.39` の上限による)で、
再評価トリガの 0.56.0–0.60.0 には入っていない。`test_json_repair_vuln_window.py` を含む
レーンの pytest は green、抑止なしの `pip-audit` は同 advisory 1 件のみを報告し、
`--ignore-vuln GHSA-xf7x-x43h-rpqh` 付きで clean。抑止は現状維持。

**再検証（2026-09-30 依存更新）**: 期限 2026-10-14 は未到来。`uv lock --upgrade` 後も
beeai レーンのロック版は **0.39.1** のまま（`beeai-framework==0.1.39` の上限による)で、
再評価トリガの 0.56.0–0.60.0 には入っていない。`test_json_repair_vuln_window.py` を含む
レーンの pytest は green、抑止なしの `pip-audit` は同 advisory 1 件のみを報告し、
`--ignore-vuln GHSA-xf7x-x43h-rpqh` 付きで clean。抑止は現状維持。期限まで 2 週間を
切ったため、次回の依存更新（または 2026-10-14 当日）で期限の延長可否を判断すること。

**再検証（2026-10-03 セキュリティ監査）**: 期限 2026-10-14 は未到来。beeai レーンの
ロック版は引き続き **0.39.1** で、再評価トリガの 0.56.0–0.60.0 には入っていない。
抑止なしの `pip-audit` は同 advisory 1 件のみを報告し、レーン限定抑止付きの
`mise run patterns:audit` は clean。脆弱コード不在の判定と抑止を現状維持し、期限日に
撤去または期限延長を再判断する。

**期限再判断（2026-10-06）: 期限を 2027-01-14 へ延長**。upstream 制約が変わった:
最新 beeai-framework **0.1.85** は `json-repair>=0.60.1,<0.61.0` を要求し、修正版に届く。
旧撤去条件 (d) の文言は形式上満たされたが、バンプはしない。scratch で
`beeai-framework==0.1.85` に上げると `uv lock` は json-repair 0.60.1 に解決するが、
offline fake（`tests/support/fake_chat_model.py`）が依存する
`beeai_framework.backend.types.ChatModelStructureOutput` が削除されており、
レーンの unit test 8 件が collection error になる。BeeAI レーンは比較用として凍結中
（`docs/hub-intake-2026-10.md` §1.3）で、ロック版 0.39.1 は脆弱コードを含まないため、
fake の書き直しはリスクを減らさない。到達しうる版は 0.39.x（現ピン）か 0.60.1 以上
（最新）のどちらかで、再評価トリガ（ロック版が 0.56.0–0.60.0）は依然として起きない。
抑止は維持し、コメントの upstream 制約記述と期限だけを更新した。

**Worked example (suppression applied 2026-09-05, no fix available)**: nltk 3.10.3 (a
transitive dependency of `patterns/frameworks/llamaindex` / `patterns/rag` via
llama-index-core) had **PYSEC-2026-3740** (GHSA-8mgp-746c-j5xp / CVE-2026-81726, a
File sandbox bypass where the model-artifact import/export helpers call the
built-in `open()` on caller-controlled paths instead of the pathsec-aware
helpers, escaping the sandbox boundary) registered against it, turning
`patterns:audit` red on the llamaindex / rag lanes after the dependency
refresh.

Step (a) **confirm no fix release exists**: the advisory's `fixed_in` is empty.
The latest nltk on PyPI is **3.10.3 itself** — there is no newer version to
bump into. The 2026-07 PYSEC-2026-597 (same nltk, same 2 lanes) was closed by
bumping 3.9.4 → 3.10.0, but that option doesn't exist here.

Step (b) **reachability assessment — not reachable**. Two independent grounds:

- The advisory itself states its preconditions: it's only exploitable when the
  application enables `pathsec.ENFORCE=True` **and** lets untrusted input
  choose a model import/export path. This repository does neither.
- None of the affected components (`TransitionParser.train` / `.parse`,
  `AveragedPerceptron.save` / `.load`, `PerceptronTagger.save_to_json`,
  `save_maxent_params`) is called. Neither lane's `src/` imports a single nltk
  symbol; the only place llama-index-core touches nltk is
  `indices/keyword_table/utils.py` (for stopword lookups). Neither lane builds
  a keyword-table index — retrieval goes through the in-memory
  `SimpleVectorStore`.

Step (c) **apply a lane-scoped suppression**. It's applied in three places —
`mise.toml` (the llamaindex branch and the rag line of `patterns:audit`),
`patterns-ci.yml` (the llamaindex entry in the lane matrix), and
`security.yml` (the llamaindex / rag entries in the patterns-pip-audit
matrix) — all with `--ignore-vuln PYSEC-2026-3740`. As with the beeai
json-repair suppression, this is a temporary measure needed because
pip-audit matches against declared ranges, not reachability.

Step (d) **removal condition**: once nltk publishes a fix release, bump it
with `uv lock --upgrade-package nltk` and remove the `--ignore-vuln` in all
three places immediately. **Review by 2026-11-05**.

**Tracking issue: not yet filed**. requires suppression entries to
reference a tracking issue, and this entry does not yet meet that
requirement — for now, this dated entry is its own tracking record. File a
GitHub issue before the review deadline and backfill its number into the
three comments above and into this entry. (Compare the beeai
GHSA-xf7x-x43h-rpqh suppression, which is tracked by issue #30 — that's the
correct form.)

**Re-verified (2026-09-19 dependency refresh)**: the 2026-11-05 review deadline
has not lapsed. `uv lock --upgrade` left nltk at **3.10.3** in both lanes, and
PyPI still lists 3.10.3 as the latest release with `fixed_in` empty — step (a)
still has nothing to land. Neither lane's `src/` gained an nltk import, so the
step (b) reachability argument is unchanged. Raw `pip-audit` reports exactly
this one advisory per lane; with `--ignore-vuln PYSEC-2026-3740` both lanes are
clean. Suppression retained as-is; the tracking issue is still to be filed.

**Re-verified (2026-09-30 dependency refresh)**: the 2026-11-05 review deadline
has not lapsed. `uv lock --upgrade` left nltk at **3.10.3** in both lanes, and
PyPI still lists 3.10.3 as the latest release and pip-audit still reports no
fix version, so step (a) still has nothing to land. Neither lane's `src/` gained
an nltk import, so the step (b) reachability argument is unchanged. Raw
`pip-audit` reports exactly this one advisory per lane; with `--ignore-vuln
PYSEC-2026-3740` both lanes are clean. Suppression retained as-is; the tracking
issue is still to be filed.

**Re-verified (2026-10-03 security audit)**: the 2026-11-05 review deadline
has not lapsed. PyPI still lists **3.10.3** as the latest nltk release, and raw
`pip-audit` still reports PYSEC-2026-3740 with no fix version in both lanes.
Neither lane's source imports nltk, while `mise run patterns:audit` is clean with
the existing lane-scoped suppression. Suppression retained; the tracking issue
remains to be filed before the review deadline.

**Retired (2026-11-14 dependency refresh)**: step (d) has landed. Both lanes now
lock nltk **3.10.4** (`patterns/frameworks/llamaindex/uv.lock`,
`patterns/rag/uv.lock`), and raw `uv run pip-audit` — with no `--ignore-vuln` —
reports "No known vulnerabilities found" in both; `osv-scanner scan -r .` agrees
(its only remaining hit is the beeai json-repair advisory above). The
`--ignore-vuln PYSEC-2026-3740` flag and its comments were therefore removed
from every place it was applied: `mise.toml` (llamaindex branch + rag line of
`patterns:audit`), `patterns-ci.yml` (llamaindex matrix entry + the rag job's
pip-audit step) and `security.yml` (llamaindex / rag matrix entries). The
2026-11-05 review deadline had lapsed by nine days when this was caught, and the
tracking issue was never filed — the suppression outlived its removal condition
because nothing forces a re-check when a lockfile refresh silently lands the fix.
At that point the json-repair suppression (issue #30, review by 2027-01-14) was
the only `--ignore-vuln` in the repository.

**実例（2026-12-22 抑止適用）: Pillow CVE-2026-137940**（GHSA-rr9w-vmjp-9cg9、`PIL.ImageMath` の整数除算・剰余の
オーバーフローによるプロセス異常終了）。`patterns/frameworks/llamaindex` と `patterns/rag` の推移的依存
`pillow` 13.0.0 が該当する。手順 (a): 13.0.0 が最新で修正版は未公開。手順 (b): 両レーンの `src/`・`tests/` と
`PIL` 以外の依存パッケージに `ImageMath` の参照はなく、到達しない。手順 (c): リポジトリ所有者 `Fukuchan77` の承認を得て、
`mise.toml`・`patterns-ci.yml`・`security.yml` の該当 2 レーンだけに `--ignore-vuln CVE-2026-137940` を追加した。
手順 (d): 修正版が出たら `pillow` を更新して直ちに撤去する。**見直し期限 2027-01-20**、追跡は issue #86。

## 期限の統一(2026-12-28)

見直し期限は、ハブの定例日(毎月第1・第3水曜日、JST)に揃える。正本はハブ `vaz-agentic-ai-next` の `docs/dependency-policy.md` §10。json-repair(issue #30)は 2027-01-14 から **2027-01-06** に前倒しし、Pillow(issue #86)は 2027-01-21 から **2027-01-20** に前倒しした。上の日付つきの記録は当時のまま残す。

## 抑止ポリシーの階梯（cross-repo、2026-09-08 記録）

Agentic AI 系の兄弟 repo 間で、`--ignore-vuln` をどこまで許容するかに 3 段階の差がある:

1. **最厳格 — 抑止を一切使わない**（`beeai-agentic-ai-sandbox/SECURITY-NOTES.md`）:
   fix 未提供の advisory であっても `--ignore-vuln` は使わず、バージョン上限ピンや
   到達不能性の記録のみで対応する。
2. **期限付き抑止（本 repo が採る段）**: 上記 Runbookの通り、
   `--ignore-vuln` の使用自体は許容するが、**見直し期限**と**追跡 issue への参照**を欠く
   抑止エントリは禁止する。期限が来れば手順 (a)-(d) の再評価が強制される。
   nltk PYSEC-2026-3740（本節上部、2026-11-14 に解除済み）・json-repair
   GHSA-xf7x-x43h-rpqh（issue #30）はいずれもこの段の実例。
3. **理由付き抑止**（`fastapi-pydantic-ai-agent`）: `--ignore-vuln` 追加時に到達不能性などの
   理由をコメントで残すが、日付付きの見直し期限までは必須としない。

本 repo は**第 2 段（期限付き抑止）**を採ることをここに明記する。これまでこの選択は
Runbook の運用実態から読み取れるのみで、階梯上の位置づけとしては暗黙だった。

## 上限ピンによる脆弱版回避の運用（ルート、2026-08-22 依存更新）

`--ignore-vuln` による**抑止**とは逆向きの措置として、解決器が脆弱版へ**後退**する
のを上限ピンで塞ぐ運用を記録する。抑止が「advisory を無視する」のに対し、これは
「脆弱版が選ばれないよう解空間を狭める」措置であり、pip-audit は green のままとなる。

**事象**: ルート `pyproject.toml` に対する `uv lock --upgrade` が litellm を
**1.97.0 → 1.83.0 へダウングレード**した。原因は次の上流制約の衝突である。

- litellm は openai 3.x を未採用 — 1.83.1 以降・最新 1.97.0 まで、全リリースが
  `openai==2.x` または `openai<3.0.0,>=2.20.0` を宣言する。
- pydantic-ai-slim は `openai` extra のフロアを **2.32.0 で `openai>=3.0.0` へ引き上げた**。

両者を同時に満たす唯一の解が litellm 1.83.0（`openai>=2.8.0` に上限が無い唯一の
リリース。上流の宣言漏れであって互換性の表明ではない）であり、解決器はそこへ後退した。

**実測**: その解に対する pip-audit は litellm 1.83.0 に **11 件の既知脆弱性**を報告した
（PYSEC-2026-388 / 391 / 2598 / 2599 / 2600 / 2601 / 2602 / 3476 / 3477 / 3479、
修正は 1.83.7–1.84.0 に分散）。すなわち「最新化」がそのまま**脆弱性の新規導入**になる
構図であり、ロック更新を無検証で受け入れてはならない実例である。

**措置**: ルートの `litellm` extra と dev グループの双方へ `openai<3.0.0` を宣言した
（`pyproject.toml` の）。これにより litellm は最新 1.97.0（脆弱性なし）に留まり、
pydantic-ai-slim は openai 2.x を許容する **2.31.x 系**に据え置かれる。dev グループにも
重複して宣言するのは、extra を含まない dev のみの解決が再び 1.83.0 へ後退しうるためである。

**撤去条件**: litellm が `openai>=3` を宣言するリリースを出した時点で上限ピンを削除し、
pydantic-ai-slim を 2.32.0 以降へ引き上げる。それまでルート単独では slim 2.32+ を採用しない。

**レーンへの非波及**: 本上限ピンは**ルート限定**である。litellm を持たない
`patterns/frameworks/pydantic-ai` / `sse` / `deep-research` / `hitl` の4レーンは
制約を受けず、pydantic-ai-slim 2.33.0 + openai 3.3.1 を採用する（全レーン
pip-audit green・テスト green を実測確認済み）。

## OWASP Agentic AI Top 10（2025-12）/ LLM Top 10 2025 マッピング

| リスク | 本パターン集での緩和策 |
|---|---|
| 過剰なエージェンシー / Insecure Tool Use | routing: 経路語彙を `Literal` で固定し、語彙外は ValidationError（silent fallback 禁止）。orchestrator-workers: `max_workers` 上限でプランナ出力の暴走を遮断し、切り捨てを `truncated` で可視化 |
| Unbounded Consumption | ワーカー数上限 + Workflow タイムアウト（llamaindex レーン）。結合テストは出力長に依存しない契約レベルアサーション |
| プロンプトインジェクション（LLM01） | 本イテテーションは外部データ取り込みなし。RAG イテレーションで Docling 取り込み層に入力検証を実装予定。OWASP 公式の通り RAG/fine-tuning は緩和を完結しない（"research shows that they do not fully mitigate prompt injection vulnerabilities"）前提で多層防御を設計する |
| サプライチェーン | レーン毎 lockfile + pip-audit + dependabot。beeai-framework は内部 API 依存（テストフェイク）のため**厳密ピン**。litellm / ibm-watsonx-ai のルート watchlist 運用を踏襲 |
| 機微情報漏洩 | gitleaks pre-commit はリポジトリ全域（patterns/ 除外なし）。モデル ID ハードコード禁止ガードも同様 |

### autonomous-agent ガードレール → OWASP Agentic AI マッピング

autonomous-agent は唯一の「Agent」型パターンで OWASP Agentic AI Top 10 の主戦場。
契約 `AgentRunResult.stop_reason`（`Literal["completed", "max_iterations",
"budget_exceeded", "denied", "disallowed_tool"]`、`test_contract_drift.py` で
語彙固定）が、どのガードレールでループが止まったかを型レベルで記録する。4ガードレールは全3レーン
（pydantic-ai / beeai / llamaindex）で契約レベル共通化されている
（[autonomous-agent/README.md](autonomous-agent/README.md) §セキュリティ）。

| ガードレール | OWASP Agentic AI リスク項目 | 緩和メカニズムと契約面 |
|---|---|---|
| ツール許可リスト（`allowed_tools`、最小権限） | 過剰エージェンシー / Insecure Tool Use | 許可外ツールは**実行せず**、拒否 observation を記録して**ループ停止**・`stop_reason="disallowed_tool"`（ハード停止、`denied` とは判別可能）。試行は `steps` に記録 |
| 危険操作のヒューマン承認フック（`approval_hook`） | Human-in-the-loop bypass / 過剰エージェンシー | `dangerous=True` ツールは呼出前に承認要求、否認で**ループ停止**・`stop_reason="denied"`・`final_output=None` |
| ループ毎予算消費記録（`budget`） | Unbounded Consumption（無制限消費） | `_budget_spent(response)` をレーン毎1点に閉じ込めトークンを決定論集計、`total_budget_spent > budget` で**ループ停止**・`stop_reason="budget_exceeded"` |
| 最大反復数（`max_iterations`） | Unbounded Consumption（無制限消費） | 反復上限到達で**ループ停止**・`stop_reason="max_iterations"`。暴走ループ／無限エージェンシーの上界を契約で固定 |

多層防御: 実行 / 拒否（refused）/ 否認（denied）の全試行を
`AgentRunResult.steps` に記録し、監査証跡が silent empty にならないことを契約で
保証する（Repudiation / Untraceability の緩和）。予算は非負整数トークン
（`int`）で会計し、コスト換算は将来イテレーションに委ねる（spec 注記）。
fan-out は無く逐次ツールループのため、本パターンの無制限消費対策はワーカー数
上限ではなく `max_iterations` ＋ `budget` の二重上界で構成する（routing /
orchestrator-workers の `max_workers` とはレーン横断で対称）。

### RAG 応用レイヤ → OWASP LLM Top 10 マッピング

RAG（`patterns/rag/`）は検索済みコンテキストを LLM 生成へ供給する応用レイヤで、
ワークフローパターンとは別系統のリスク面を持つ。RAG 固有リスクを OWASP LLM
Top 10（2025）へマッピングし、契約レベルの緩和策と対応づける。

| RAG 固有リスク | OWASP LLM Top 10（2025） | 本レーンでの緩和策と契約面 |
|---|---|---|
| **インデックス汚染**（信頼できない文書がコーパスに混入し、汚染チャンクが検索される） | LLM08 Vector and Embedding Weaknesses ／ **過度の依存**（汚染された検索結果の無批判な信頼） | 取り込みは固定資産（`sample.docling.json`）に限定し変換器を CI 経路外へ。`chunk_id` 序数導出 + golden スナップショット（`golden_chunks.json`）で**チャンク境界の改変を回帰検知**。本番取り込み層の入力検証は後続イテレーションで多層防御として実装 |
| **引用なりすまし**（dangling citation: 検索されていない `chunk_id` を指す捏造引用） | **過度の依存**（Misinformation / Overreliance） | `validate_citations` が各 `Citation.chunk_id` の検索済み集合メンバシップを検証し、未検索 id は `DanglingCitationError` で **loud-fail**。引用ゼロは `EmptyCitationError`。引用は飾りでなく**接地を契約で強制** |
| **PII を含むチャンクの露出**（個人情報を含むチャンクが検索・引用され回答へ漏出） | LLM02 **データ漏洩**（Sensitive Information Disclosure） | in-memory `SimpleVectorStore` 既定で外部ベクタ DB へ PII を流出させない（CVE-2025-1793 回避）。コーパスの PII 除去は取り込み層の責務として後続イテレーションで実装。gitleaks がリポジトリ全域（RAG 固定資産を含む）を走査し、秘匿情報のコミットを遮断 |

**pre-commit 不変条件**: `gitleaks` と `forbid-hardcoded-model-ids`
の2フックは **`exclude: ^patterns/` を持たず、RAG レーンを含む patterns/ 全域を
走査する**（`.pre-commit-config.yaml`）。レーン品質ゲート（ruff/format/typecheck）
の3フックは `mise run patterns:check` と patterns-ci.yml へ委譲するため
`exclude: ^patterns/` を持つが、**秘匿情報スキャンとモデル ID ハードコード禁止は
リポジトリ全域の不変条件**として RAG レーンも例外なく対象に含む。

### SSE 配信応用レイヤ → OWASP マッピング

SSE 配信（`patterns/sse/`）は長命なストリーミング接続でエージェント実行の進行
イベントを `text/event-stream` 配信する応用レイヤで、ワークフローパターンとは別
系統のリスク面（接続あたりリソース蓄積・`data:` 行への情報漏洩）を持つ。SSE 固有
リスクを OWASP（無制限消費 / データ漏洩）へマッピングし、契約・実装レベルの緩和策と
対応づける。

| SSE 固有リスク | OWASP（2025） | 本レーンでの緩和策と契約面 |
|---|---|---|
| **イベントへの機微情報混入**（生プロンプト全文・認証情報・スタックトレースが `data:` 行へ漏出し、プロキシ/ブラウザにキャッシュされる） | LLM02 **データ漏洩**（Sensitive Information Disclosure） | イベント契約を最小フィールド設計とし、生プロンプト全文・認証情報を `data` に**載せない方針を README に明記**。`ErrorEvent.message` は `"<ExcType>: <str(exc)>"` の1行要約のみで traceback 非掲載。サニタイズは producer 責務とし field 制約にはしない（過剰な型制約で運用者に誤った安全感を与えない） |
| **無制限のストリーム消費**（終端マーカー欠落 / 暴走 producer で接続・ジェネレータが解放されず蓄積） | **Unbounded Consumption**（無制限消費） | 本体ジェネレータに `_MAX_EVENTS=1000` の runaway-backstop と `send_timeout=60s`（stalled client 対策）。`completed` / `error` の終端マーカーで明確終端し、実行中エラーの silent 打ち切りを禁止して必ず `error` で終端 |
| **切断時のリソースリーク**（クライアント早期切断後もサーバ側ジェネレータ・保持リソースが残存し接続あたり蓄積） | **Unbounded Consumption**（接続あたりリソース蓄積） | `await request.is_disconnected()` の協調ポーリング + `except asyncio.CancelledError: <cleanup>; raise` + `finally: aclose` でジェネレータを確実停止・リソース解放。ネットワーク I/O ゼロの ASGI scope 直接駆動テスト（`asgi_driver` で `http.disconnect` 注入）が cancel 経路の解放を hermetic に立証 |
| **認証前提の不在**（無認証の長命接続を誰でも開ける） | 過剰な公開面 / Unbounded Consumption | 本イテレーションは**認証前提**を契約・README に明記し、接続あたりリソース上限（上記2行）は実装済み。本格的な認証・レート制限は spec Out of Scope として後続イテレーションへ繰り越す（境界を誇張しない） |

**pre-commit 不変条件**: `gitleaks` と `forbid-hardcoded-model-ids` の
2フックは **`exclude: ^patterns/` を持たず、SSE レーンを含む patterns/ 全域を走査
する**（`.pre-commit-config.yaml` で実測確認: `gitleaks` は `exclude` 宣言なし、
`forbid-hardcoded-model-ids` は `exclude: ^(tests/.*|src/.*/config\.py)$` のみで
`patterns/` に非該当 → `patterns/sse/src/patterns_sse/app.py` 等は両フックの走査
対象に含まれる）。レーン品質ゲート（ruff / format / typecheck）の3フックは
`exclude: ^patterns/` を持ち `mise run patterns:check` と patterns-ci.yml の `sse`
ジョブへ委譲するが、**秘匿情報スキャンとモデル ID ハードコード禁止はリポジトリ全域の
不変条件**として SSE レーンも例外なく対象に含む（RAG レーンと同一規律、 の拡張）。

### Deep Research 応用レイヤ → OWASP マッピング

Deep Research（`patterns/deep-research/`）は **Multi-Agent System**（lead＋並列
sub-researcher＋report writer）でクエリを自律調査する応用レイヤで、(a) 並列ファンアウトと
反復ループによる**コスト/エージェンシ暴走**、(b) 検索結果（外部データ）経由の**間接プロンプト
インジェクション**、(c) 出典を捏造する**引用スプーフィング**という、Agentic AI 特有のリスク面を
持つ。Multi-agent は単一エージェントの ~15x トークンになり得る（Anthropic）ため、上限設計が中核の
緩和策となる。

| Deep Research 固有リスク | OWASP（Agentic AI / LLM 2025） | 本レーンでの緩和策と契約面 |
|---|---|---|
| **無制限ファンアウト**（プランナが大量の subquestion を出し並列 LLM 呼び出しが暴走） | 過剰なエージェンシー / **Unbounded Consumption** | `max_researchers` で `plan.subquestions[:cap]` に上限化し、切り捨てを `ResearchReport.truncated` で可視化（orchestrator-workers の `max_workers` 規律）。非正の cap は `ValueError` で loud-fail |
| **無制限の反復ループ**（researcher が「十分」と判断せず search→read→reflect を回し続ける） | **Unbounded Consumption** / 過剰なエージェンシー | researcher 毎に `max_iterations` 上限、到達時は `Finding.truncated`/`iterations` で記録（autonomous-agent の `max_iterations` 規律の移植）。各検索は `top_k` で出力量を上限化 |
| **検索結果経由の間接プロンプトインジェクション**（汚染された検索スニペットが researcher を誘導） | LLM01 **プロンプトインジェクション** | researcher が到達できる外部 I/O は注入された `SearchProvider` **のみ**（最小権限、任意 URL/ツール実行不可）。RAG 同様 grounding は注入を完全には除去しない前提で、引用健全性検証（下行）と上限設計の多層防御を併用 |
| **引用スプーフィング**（実在しない出典をでっち上げる） | LLM09 **誤情報** / LLM02 データ漏洩 | 各 `Citation` は researcher が実際に取得した `SearchResult` に対応必須。空引用 `EmptyCitationError`、未取得出典の dangling 引用 `DanglingCitationError` で loud-fail（RAG の引用健全性を移植、`chunk_id=f"{source}::{locator}"` をキーに検証） |
| **進捗イベントへの情報漏洩**（`ProgressEvent` に生プロンプト/認証情報が混入） | LLM02 **データ漏洩** | `ProgressEvent` は最小フィールド設計（objective / count / subquestion 説明 / 件数のみ）。生プロンプト全文・認証情報・traceback を載せない |
| **検索鍵/モデル ID の混入** | サプライチェーン / 機微情報漏洩 | ライブ検索の鍵・エンドポイント・モデル ID は env 専属（`DEEP_RESEARCH_SEARCH_BACKEND` / `TAVILY_API_KEY` / `SEARXNG_URL` / `OLLAMA_*`）。`load_search_provider()` は重いクライアントを遅延 import し unit/CI をネットワークフリーに保つ |

**拡張点（文書化済み）**: token-budget seam（autonomous-agent の `_budget_spent` = `ModelResponse.usage`
合算に相当）をファンアウトに被せれば、~15x トークンのコストを明示予算で打ち切れる。v1 は cap で抑制し、
予算ガードレールは拡張点として明記する。

**pre-commit 不変条件**: `gitleaks` と `forbid-hardcoded-model-ids` は
`exclude: ^patterns/` を持たず、Deep Research レーンを含む patterns/ 全域を走査する
（RAG / SSE レーンと同一規律）。

### HITL 応用レイヤ → OWASP マッピング

HITL（`patterns/hitl/`）は停止・承認・再開のガードレールを主目的とする応用レイヤで、
承認ゲート・使用量制限の通算・セッション正本化・監査証跡の4機構が Agentic AI 特有の
リスク面へ直接対応する（実装基盤 + セキュリティ強化）。

| 機構 | OWASP リスク項目 | 緩和メカニズムと実装面 |
|---|---|---|
| 承認ゲート（`Tool(requires_approval=True)` → `ApprovalRequired` → `DeferredToolRequests`） | 過剰なエージェンシー / Insecure Tool Use | 承認対象ツールは呼出前に**停止**し、`ToolApproved`/`ToolDenied` の明示判断なしには実行されない。否認は `denial_message` を伴い実行させない（012、`agent.py`） |
| `UsageLimits` の停止・再開通算（`HitlBudgetExceededError`） | Unbounded Consumption（無制限消費） | request / tool-call / token の3上限をセッション横断で**通算**し、超過は `/run`・`/resume` いずれの経路でも `429` へ写像してセッションを失効（消費不可へ） |
| セッション衛生 + サーバー正本履歴（`claim`/`consume`/`settle_pending`/`release`、`ResumeRequest` の `extra="forbid"`） | 信頼できない入力面（LLM01 の間接経路含む） | session id は CSPRNG（`uuid4`）生成で列挙不能、`message_history`/`usage` はクライアント供給を受理せずサーバー側ストアのみを正本化。CVE-2026-25580/46678 の攻撃経路（信頼できない履歴 / URL 注入）を設計面で遮断 |
| マスク済み監査証跡（`AuditEvent`） | アカウンタビリティ / 機微情報漏洩 | 承認判断1件＝イベント1件を記録し、`override_args` は**キー集合のみ**（生値非掲載）。エクスポータ失敗は fail-soft で業務フロー（承認・再開）を止めない |
| 依頼者/承認者の分離（`Authenticator` / `Principal`、`/resume` の承認者ロール + requester ≠ approver） | 過剰なエージェンシー / Broken Access Control（職務分離: CWE-862/654） | 認証済み主体の注入を必須化し、`/run` の依頼者が自分の承認待ちを自分で承認することを `403` で拒否。拒否してもセッションは消費しない。承認者の `subject` を監査イベントへ記録（2026-12-10 レビュー対応） |
| 有界セッションストア + 入力長上限 | Unbounded Consumption（CWE-770/401） | consumed は削除、TTL 失効、最大件数で古い順に追い出し。`prompt`/`query` は 8192 文字、`Decision.message` は 1024 文字。SSE の `error` イベントは固定文言 + 相関 ID のみ（CWE-209、詳細はサーバーログ） |

**pre-commit 不変条件**: `gitleaks` と `forbid-hardcoded-model-ids` は
`exclude: ^patterns/` を持たず、HITL レーンを含む patterns/ 全域を走査する
（RAG / SSE / Deep Research レーンと同一規律）。

## 公式参照（ガードレール / プロバイダ非依存）

- AWS — Amazon Bedrock Agents（ユーザーガイド）: https://docs.aws.amazon.com/bedrock/latest/userguide/agents.html
- AWS — Well-Architected Generative AI Lens: https://docs.aws.amazon.com/wellarchitected/latest/generative-ai-lens/generative-ai-lens.html

Bedrock Agents のマネージドなツール実行・オーケストレーション・ガードレールに相当する責務を、
本リポジトリは特定プロバイダにロックインせず**契約レベル**で実現する（`Tool` Protocol + 最小権限
`allowed_tools`、`stop_reason` 閉語彙による型レベル記録、3 lane 横断同一化）。GenAI Lens の
コスト・運用上の上限設計は fan-out 上限・`max_iterations` ＋ `budget` の二重上界・hermetic 評価
ゲートに対応する（改善提案 P3、詳細は
verification.md §References）。

## 既知の制約（Accepted Risk）

| 項目 | リスク | 受容根拠 / 見直し条件 |
|---|---|---|
| pydantic-ai v2 系の追従 | API 破壊変更 | 検証目的の意図的採用（ユーザー決定）。**GA 系フロアを採用済み**（root/frameworks `>=2.3.0`、HITL `>=2.9.0` 時点）。マイナー更新の破壊変更は各レーンの `mise run patterns:check` / `patterns:audit` が loud に検知する |
| beeai フェイクの内部 API 依存 | バンプで破損 | 公式モック不在（upstream #750）。厳密ピン + スモークテストのドリフト検知で受容。**公式テスト API 公開時に移行** |
| BeeAI の手動スパン計装 | LLM 呼び出し粒度のスパン欠落 | 0.1.x に依存可能な公式 OTel API がない。パターン粒度のスパンで を満たす。**上流の計装 API 安定時に見直し** |
