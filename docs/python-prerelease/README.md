# Python prerelease lane

この directory は、先行版 CPython（3.15 beta、3.16 alpha）の検証記録を日付ごとに残す。`next-agentic-stack` の Node 27 alpha
レーンと同じ構成で、先行版の検証は検証区分の本リポジトリに集約し、ハブ・`secure-dev-roadmap`（本番）と
`genai-lab-ts`・`from-genai-to-agentic-ai`（学習）は stable の Python のままにする（ハブ `docs/dependency-policy.md` §9.8）。
仕様は [spec 014 Requirement 6](../../specs/014-hub-python-beta-lane/spec.md)。

- 実行: `bash scripts/verify-python-prerelease.sh --python 3.15`（`--lane PATH` で lane を絞れる）。lane ごとに使い捨ての環境を作り、
  `uv sync --all-groups --locked`・ruff・pyright・pytest を実行して 1 lane 1 行の表を出す。lane の `.python-version` は変えない。
- CI: `.github/workflows/python-prerelease-lane.yml`（`continue-on-error`。`workflow_dispatch` と、スクリプトやワークフローを変える PR だけ。
  スケジュールは `tests/unit/test_ci_usage_policy.py` が security 専用に保つので置かない）。
- 記録: `YYYY-MM-DD-<topic>.md` に、CPython の版、lane ごとの結果、失敗の原因と阻害要因の所在を、失敗も含めて書く。
  3.15 の阻害要因表は [docs/hub-intake-2026-10.md](../hub-intake-2026-10.md) が正本で、矛盾したらそちらを更新する。

## 検証記録

| 日付 | 対象 | 結論 | 記録 |
| --- | --- | --- | --- |
| 2026-12-11 | CPython 3.15.0b4 / 3.16 alpha | 11 lane 中 10 lane が 3.15.0b4 で ruff・pyright・pytest まで通る。beeai だけが `fastuuid` の cp315 wheel が無く install で落ちる。3.16 alpha は uv 0.11.32 が配布しておらず未実行 | [記録](2026-12-11-python-315.md) |
