# 017-python-315-floor

## Project Description

本リポジトリの Python の下限を 3.14 から 3.15 に上げる。依頼者はリポジトリ所有者 `Fukuchan77`(2026-12-28)。
事前の検証で、CPython 3.15.3 では全レーンの sync・ruff・pyright・pytest が通ることを確認した。

## Requirements

1. ルートと `patterns/` の全レーン SHALL declare `requires-python >=3.15` and `.python-version` 3.15。
2. mise・Ruff・Pyright・pre-commit・CI の版指定 SHALL match 3.15。
3. 先行版検証ワークフロー SHALL verify only 3.16(3.15 は通常のゲートが検証する)。
4. 依存の版は、下限の変更で必要になる範囲を超えて変えない。
5. ハブの依存を検証する `scripts/verify-hub-python.sh` は変えない(ハブは 3.14)。
