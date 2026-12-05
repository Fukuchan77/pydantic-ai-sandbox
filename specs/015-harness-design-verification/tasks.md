# 015-harness-design-verification — Implementation Tasks

Requirements phase: tasks are a plan, not yet approved. TDD (赤 → 緑) per item; each item ends with a record under `docs/`.

- [ ] 1. `patterns/harness/` を独立 uv プロジェクトとして用意する(NFR-3、NFR-1)
  _Requirements:_ 5, NFR-3
- [ ] 2. H-5 層境界テスト(import-linter)を最初に入れ、以降の層がその契約の中で育つようにする
  _Requirements:_ 5.1, 5.2
- [ ] 3. H-1 Cedar 認可
  _Requirements:_ 1.1, 1.2, 1.3, 1.4
- [ ] 4. H-2 時間窓の累積ガード
  _Requirements:_ 2.1, 2.2, 2.3
- [ ] 5. H-3 MCP ツール定義のピン留め
  _Requirements:_ 3.1, 3.2
- [ ] 6. H-4 ハッシュ連鎖の監査台帳と PII マスキング
  _Requirements:_ 4.1, 4.2, 4.3, 4.4
- [ ] 7. 各項目の検証記録を `docs/` に書き、ハブへ 1 項目 1 PR で渡す
  _Requirements:_ 6.1, 6.2
