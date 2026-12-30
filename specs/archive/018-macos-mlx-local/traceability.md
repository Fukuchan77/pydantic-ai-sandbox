# 018-macos-mlx-local — Traceability

| Requirement | Task | Test / evidence |
| --- | --- | --- |
| 1 | 1, 2 | `test_mlx_provider.py`(送信内容とツール呼び出しの往復)、実機の往復は `test_mlx_chat_e2e.py`(2026-12-30 に Mac で `mlx-lm` と `vllm-mlx` の両方が成功) |
| 2 | 1, 2 | `test_mlx_provider.py::test_mlx_requires_model_name` |
| 3 | 1, 2 | `test_mlx_provider.py::test_chat_round_trip_uses_tool_output` |
| 4 | 1, 2 | `test_mlx_provider.py::test_chat_round_trip_uses_tool_output`(`OPENAI_*` を設定して確認) |
| 5 | 1, 2 | `test_mlx_provider.py::test_mlx_is_rejected_in_fallback_order` |
| 6 | 1, 2 | `test_mlx_serve_script.py`(`uname` / `sw_vers` / `uvx` を差し替え)。2026-12-30 に Mac で両サーバーの起動を確認 |
| 7 | 3 | `docs/macos-mlx.md` の「実機で未確認の項目」 |
| 8 | 1, 2 | 既存テスト一式 |
