# 016-remove-beeai-lane

## Project Description

BeeAI Framework のレーン(`patterns/frameworks/beeai`)を削除する。このレーンは比較用として凍結しており、
`beeai-framework==0.1.39` の厳密ピン、内部 API に依存するオフラインのフェイク、レーン限定の
`--ignore-vuln`(issue #30)の維持が、版の更新の足かせになっていた。依頼者はリポジトリ所有者
`Fukuchan77`(2026-12-28)。削除したコードは git の履歴にだけ残し、以後は参照しない。

## Requirements

1. THE sandbox SHALL NOT contain the `patterns/frameworks/beeai` lane。
2. CI・監査・Dependabot・mise・検証スクリプトは、存在しないレーンを登録しない。
3. BeeAI 向けの `--ignore-vuln GHSA-xf7x-x43h-rpqh` を全適用面から削除し、issue #30 を閉じる。
4. 現行の案内文書は BeeAI レーンを現役として記述せず、壊れたリンクを残さない。
   日付つきの検証記録と過去の spec は、当時の記録としてそのまま残す。
5. 残る 2 フレームワークのレーン(pydantic-ai / llamaindex)と `patterns/contracts` の
   挙動は変えない。
