# Python prerelease lane

この directory は、先行版 CPython（3.16 alpha。3.15 は 2026-12-28 に下限になった）の検証記録を日付ごとに残す。`next-agentic-stack` の Node 27 alpha
レーンと同じ構成で、先行版の検証は検証区分の本リポジトリに集約し、ハブ・`secure-dev-roadmap`（本番）と
`genai-lab-ts`・`from-genai-to-agentic-ai`（学習）は stable の Python のままにする（ハブ `docs/dependency-policy.md` §9.8）。
仕様は。

- 実行: `bash scripts/verify-python-prerelease.sh --python 3.16`（`--lane PATH` で lane を絞れる）。lane ごとに使い捨ての環境を作り、
  `uv sync --all-groups --locked`・ruff・pyright・pytest を実行して 1 lane 1 行の表を出す。lane の `.python-version` は変えない。
- CI: `.github/workflows/python-prerelease-lane.yml`（`continue-on-error`。`workflow_dispatch` と、スクリプトやワークフローを変える PR だけ。
  スケジュールは `tests/unit/test_ci_usage_policy.py` が security 専用に保つので置かない）。
- 記録: `YYYY-MM-DD-<topic>.md` に、CPython の版、lane ごとの結果、失敗の原因と阻害要因の所在を、失敗も含めて書く。
  3.15 の阻害要因表は [docs/hub-intake-2026-10.md](../hub-intake-2026-10.md) が正本で、矛盾したらそちらを更新する。

## 検証記録

`frameworks/beeai` は 2026-12-28 に削除した。下の記録にある同レーンの結果と実行コマンドは当時のもの。

| 日付 | 対象 | 結論 | 記録 |
| --- | --- | --- | --- |
| 2026-12-22 | CPython 3.15.3 / 3.16.0a3 | 3.15.3 は 11 lane すべて sync し、root の版固定テストとクラウド環境由来の失敗を除いて通る。3.16.0a3 は 3 lane が sync で失敗し、他は pytest が失敗 | [記録](2026-12-22-python-315-316.md) |
| 2026-12-11 | CPython 3.15.0b4 / 3.16 alpha | 11 lane 中 10 lane が 3.15.0b4 で ruff・pyright・pytest まで通る。beeai だけが `fastuuid` の cp315 wheel が無く install で落ちる。3.16 alpha は uv 0.11.32 が配布しておらず未実行 | [記録](2026-12-11-python-315.md) |
