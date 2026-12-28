# 016-remove-beeai-lane — Design

- レーンのディレクトリを `git rm` する。レーンは独立した uv プロジェクトで、他レーンはこれに依存しない
  (各レーンの smoke テストが兄弟レーンの import を禁じている)ので、他の lockfile は変わらない。
- 登録箇所(`patterns-ci.yml`、`security.yml`、`patterns-integration-ollama.yml`、`dependabot.yml`、
  `mise.toml`、`scripts/verify-python-prerelease.sh`)から除く。
- 回帰ガード: `tests/unit/test_security_workflow_lanes.py` に、監査 matrix と Dependabot が
  実在しないレーンを指さないことの検査を足す。既存の検査は「実在するレーンの登録漏れ」だけを見ていた。
- 必須チェックは集約ジョブ `CI status` なので、ruleset は変えない。
- 6 パターンの契約は変えない。各パターン README の比較表と説明から BeeAI の行を外す。
