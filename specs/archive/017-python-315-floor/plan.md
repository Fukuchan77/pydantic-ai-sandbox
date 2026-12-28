# 017-python-315-floor — Design

- 版の正本は `tests/unit/test_python_baseline.py` の `EXPECTED_SERIES`。先にこれを 3.15 にして赤を確認する。
- 同じテストに、全レーンの `.python-version` と `requires-python` がルートと同じ系列である検査を足す。
- 各 `uv.lock` は `uv lock` で作り直す(`--upgrade` は付けない)。
- `sentinel` は 3.15 で組み込み名になったので、テストの同名変数を改名する(Ruff A001)。
- rag の `tree-sitter` は cp315 の wheel が無くソースビルドになる(C コンパイラが必要)。README に書く。ルートの `fastuuid` は litellm の marker により 3.15 では入らない。
