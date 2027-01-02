# `agentic-doc-starter` からの知見(2027-01-02)

姉妹の `agentic-doc-starter`(文書レビューのスターター)を作る間に分かったことを、本リポジトリに当てはめた記録。
ハブへ当てはめた分は `vaz-agentic-ai-next/docs/cross-repo-adoption-review.md` の §13 にある。

## 当てはめて直したもの

| 知見 | 対応 |
| --- | --- |
| 長い思考の後、ローカルの Granite はツール呼び出しを `<tools>` で囲むことがあり、`mlx-lm` では構造化出力が失われる | `llm/providers/mlx.py` が要求ごとに思考を切る |
| pydantic-ai 2.85 は端末やエージェントからの実行で、1 日 1 回 `info.pydantic.dev` に新版を問い合わせる | `mise.toml` の `[env]` に `PYDANTIC_AI_NO_VERSION_CHECK` |
| `/v1/models` の一覧は、MLX のモデルが使えるかを示さない | [macos-mlx.md](./macos-mlx.md) に確かめ方を記載 |

思考を切る変更は、要求の本文を単体テストで確かめただけで、Mac の実サーバーでは未確認。
`mise run test:integration:mlx` で確かめる。

## 進め方の知見

規則はテストに置くという本リポジトリの方針のため、`AGENTS.md` には足さない。

- テストは、守るはずの実装を壊して失敗することを確かめる。同 repo では gate が成功した状態で 187 件を壊し、
  37 件を検出できなかった。
- 手動テストや計測の PASS は、対象の処理が走ったことも検査する(本リポジトリの live テストは
  `EXPECT_LIVE_TESTS` で全件スキップを失敗にしている)。
- ワークフローは、GitHub 上で 1 回動くまで動くとみなさない。

## 当てはまらなかった、または残したもの

- 開発サーバーの公開範囲: `mise run dev` は uvicorn の既定の `127.0.0.1` で待ち受ける。
  `mise run serve` は `0.0.0.0` で、`/chat` に認証はない。信頼できるネットワーク以外では使わない。
- `uv run` を直接使う場合は `[env]` が効かない。`mise` を有効にしたシェルを使うか、同じ変数を設定する。
