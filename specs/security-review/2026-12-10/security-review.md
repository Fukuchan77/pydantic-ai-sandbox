HEAD: f75fde6ad49f58395e50a84fdd04724b9e29434f

# セキュリティトリアージ報告 — pydantic-ai-sandbox リポジトリ全体（main @ f75fde6）

- 脅威モデル: `.sdd/security/threat-model.md`（`Intent: PRODUCTION`、Base `f75fde6`）
- 規則: `~/.claude/skills/security-audit/triage-rules.md`（Stage 3–5）
- 先行レビュー: `.sdd/reviews/015-harness-design-verification-security-audit.md`（harness のみ）、台帳 `.sdd/security/reviewed-decisions.md`（依存 CVE 2 件、今回の候補とは重ならない）
- 手法: 静的解析のみ。エクスプロイトは実行していない。各候補は偽陽性を前提に置き、コードから欠陥を導き直した。

## エントリポイントの到達性（Stage 4 の前提）

- **ルートアプリ**: `src/pydantic_ai_sandbox/main.py:119` がモジュールレベルの `app` を持ち、`mise.toml:349`（`serve`）が `--host 0.0.0.0` で起動する。外部公開・本番経路にあたる。
- **`patterns/hitl`**: `create_app`（`app.py:275`）を呼ぶのは `tests/unit/*` と、`RUN_INTEGRATION_PATTERNS=1` でゲートされた `tests/integration/test_ollama_hitl_e2e.py:110,124` だけ。モジュールレベルの app も console script も無い（`pyproject.toml` に `[project.scripts]` が無い）。このため `CONDITIONAL_VIABLE` とする。
- **`patterns/sse`**: `create_app`（`app.py:125`）は `__init__.py:22` から再エクスポートされるが、src 内には起動点が無い。`CONDITIONAL_VIABLE` とする。
- **`patterns/harness` / `patterns/rate-limit`**: ライブラリのみで HTTP 面は無い。`ToolCallRequest` を組み立てているのはテストだけ。

## Findings

### [MEDIUM] `/resume` に承認者の識別が無く、`/run` の依頼者が自分の承認待ちツール呼び出しを自分で承認できる

- **Location**: `patterns/hitl/src/patterns_hitl/app.py:244-267`（`_handle_resume`。`store.claim` は 245 行目）
- **CWE**: CWE-862（Missing Authorization）。職務分離の欠如として CWE-654 にも該当する
- **Ingress**: `app.py:121`（`PendingResponse.session_id` を `/run` の呼び出し元へ返す。生成は `app.py:179-187`）→ `app.py:173-174`（`ResumeRequest.session_id` / `decisions`）→ `app.py:245` の `store.claim` → `app.py:263` の `ToolApproved(...)` → `app.py:267` の `harness.resume`
- **Review**: `VALID`。R01–R12 はすべて PASS（R06・R08 は N/A）。
  - 確認した事実: `/run` は承認ゲートで止まると `session_id` を依頼者本人に返す。`/resume` が調べるのは、その id が `pending` かどうか（`store.py:144-146`）と、決定キーが pending 集合の部分集合かどうか（`app.py:248`）の 2 点だけで、承認者が誰かは見ていない。
  - 結果として、`escalate_to_legal`（`agent.py:216`、`requires_approval=True`）や、閾値を超える `apply_discount`（`agent.py:152`）を、依頼者自身が `{"decisions":{"<id>":{"approved":true}}}` で即座に実行させられる。
  - R03: トリガーは直接的で、2 回の HTTP 呼び出しで済み自動化できる。R09: 迂回すべき緩和策が無い。
  - spec 013 は承認者の authn/authz をスコープ外と明記している（`specs/013-agentic-ai-security/spec.md:37,60,197`）。README（`patterns/hitl/README.md:113-118`）は前段に認証境界を置くよう述べるにとどまる。ただし前段で認証しても、依頼者と承認者を同一主体として通せば同じ迂回が成立する。文書はリスク受容の証拠にはなるが、安全性の証拠にはならない。
- **Viability**: `CONDITIONAL_VIABLE`。本番の起動点が無く、テストとゲート付き統合レーンだけが `create_app` を組み立てる。
- **Score**: `(4 + 3) × 1.0 × 0.7 = 4.9`（**MEDIUM**）
  - Impact 4: 規則「authz の直接迂回は最低 4」による。脅威モデルはこのゲートを CRITICAL 資産としている。ツール本体は文字列を返す fake で実際の送金は起きないが、参照実装としてゲートが無効化される点を重く見た。
  - Likelihood 3: 自明に自動化できる。
  - Multiplier: 外部 1.0 × CONDITIONAL 0.7。
- **Fix**:
  - `/resume` に承認者主体を必須にする。認証済み主体を DI し、`SessionRecord` に依頼者の主体を保存したうえで、`/resume` の主体が承認者ロールを持ち、かつ依頼者とは異なることを検証する。
  - あるいは、`/run` と `/resume` をゲートウェイで別ロールに分け、`/resume` を承認者専用の経路にする。どちらを採るかは README の authn/authz ノートに明記する。
  - spec 013 のスコープ外判断を維持する場合は、ユーザーのリスク受容としてこの finding を台帳に記録する。

### [MEDIUM] `SessionStore` に上限・TTL・削除が無く、`/run` を呼ぶたびにレコードが永続的に増える

- **Location**: `patterns/hitl/src/patterns_hitl/store.py:104-108`（`create`）。あわせて `store.py:188`（`consume` が状態を書き換えるだけで削除しない）
- **CWE**: CWE-770（上限・スロットリングの無い資源割り当て）、CWE-401
- **Ingress**: `app.py:99`（`RunRequest.prompt`）→ `app.py:330` → `harness.py:132`（`store.create`）
- **Review**: `VALID`。R01–R12 はすべて PASS（R06・R08 は N/A）。
  - R07: 未認証の外部入力がストアのサイズを左右し、上流に制限が無い。`/run` は完了時も含めて毎回 `store.create` を呼ぶ（`harness.py:132-137`）。`consume`（`store.py:188`）は `state="consumed"` に置き換えるだけで、辞書からエントリを消さない。
  - 認証もレート制限も無いので、上流で止めるものが無い。1 レコードのサイズは `LIMITS.total_tokens_limit=20_000`（`harness.py:44`）に縛られる。超過した run は `create` 前に例外になるため保存されない。それでも件数には上限が無い。
  - `/chat`（Dismissed #10）との違い: `/chat` の消費は 1 リクエスト内で終わる一過性のものだが、こちらは解放されずに累積する。
- **Viability**: `CONDITIONAL_VIABLE`（本番の起動点が無い）
- **Score**: `(3 + 2) × 1.0 × 0.7 = 3.5`（**MEDIUM**）
  - Impact 3: 単一プロセスの OOM による可用性低下。
  - Likelihood 2: 1 件ごとにモデル呼び出しが要るため、増える速度がスループットで抑えられ、実際に枯渇させるには持続的な大量送信が必要。
- **Fix**:
  - `consume` で `consumed` のエントリを削除するか、短命の墓標に置き換える。存在秘匿は `claim` が未知 id と同じ 404 を返すことで保たれる。
  - `pending` に TTL と最大件数（LRU）を設ける。
  - 前段にレート制限を置く（`patterns/rate-limit` を再利用できる）。

### [MEDIUM] HITL の `RunRequest.prompt` に長さ上限が無く、プロバイダの消費を増幅できる

- **Location**: `patterns/hitl/src/patterns_hitl/app.py:99`
- **CWE**: CWE-770
- **Ingress**: `app.py:99` → `harness.py:128`（`agent.run(prompt, ...)`）
- **Review**: `VALID`。R01–R12 はすべて PASS（R06・R08 は N/A）。
  - `prompt: str` には制約が無い。
  - `UsageLimits` の既定は `count_tokens_before_request=False`（同梱の `pydantic_ai/usage.py:605`）。そのため `total_tokens_limit=20_000` は応答を受け取った後に判定され、巨大なプロンプトはまずプロバイダへ送られる。
  - ルートアプリは同じ脅威への対策として `ChatRequest.message` に `max_length=8192` を課している（`src/pydantic_ai_sandbox/schemas/chat.py:52-56`）。プロジェクト自身の基準がこのレーンには適用されていない。
- **Viability**: `CONDITIONAL_VIABLE`
- **Score**: `(2 + 3) × 1.0 × 0.7 = 3.5`（**MEDIUM**）
  - Impact 2: 1 リクエストあたりのコストまたは計算資源の増幅。Ollama なら `num_ctx` で頭打ちになる。
  - Likelihood 3
- **Fix**: `prompt: str = Field(min_length=1, max_length=8192)` のようにルートと同じ上限を課す。上限値は settings へ外出しする。

### [MEDIUM] SSE の `RunRequest.query` に長さ上限が無い

- **Location**: `patterns/sse/src/patterns_sse/app.py:68`
- **CWE**: CWE-770
- **Ingress**: `app.py:68` → `app.py:152` → `app.py:99`（`source.stream(query)`）
- **Review**: `VALID`。R01–R12 はすべて PASS（R06・R08 は N/A）。`StringConstraints(strip_whitespace=True, min_length=1)` だけで `max_length` が無い。注入される `EventSource` は文書上、pydantic-ai の `run_stream_events` アダプタを想定しており（`app.py:4-6`）、HTTP 境界で上限を課していない点が欠陥である。
- **Viability**: `CONDITIONAL_VIABLE`
- **Score**: `(2 + 3) × 1.0 × 0.7 = 3.5`（**MEDIUM**）
- **Fix**: `StringConstraints(strip_whitespace=True, min_length=1, max_length=8192)`。

### [LOW] SSE の `error` イベントが例外の型名と生のメッセージをクライアントへ流す

- **Location**: `patterns/sse/src/patterns_sse/app.py:117-118`
- **CWE**: CWE-209
- **Ingress**: `app.py:68`（`query`）→ `app.py:99` → `app.py:104`。ここでプロバイダ例外が送出されると `app.py:118` に到達する。
- **Review**: `VALID`。R01–R12 はすべて PASS（R06・R08 は N/A）。
  - `ErrorEvent(message=f"{type(exc).__name__}: {exc}")` は任意の例外文字列をそのままクライアントへ送る。
  - pydantic-ai の `ModelHTTPError` / `UsageLimitExceeded` などは、モデル名、プロバイダ応答本文、設定済みの上限値を含みうる。
  - 攻撃者は上限の無い `query`（前項）でコンテキスト長エラーなどを誘発できる。ただし、何が漏れるかを攻撃者が選ぶことはできない。
- **Viability**: `CONDITIONAL_VIABLE`
- **Score**: `(2 + 2) × 1.0 × 0.7 = 2.8`（**LOW**）
  - Impact 2: 軽微な内部情報。
  - Likelihood 2: 漏れる内容がプロバイダ次第。
- **Fix**: クライアントには固定の汎用メッセージ（例 `"run failed"`）と相関 ID だけを返す。詳細は span と logger に記録する。HITL の固定 detail 方針（`patterns/hitl/src/patterns_hitl/app.py:84-86`）と揃える。

### [LOW] `HitlHarness` が常に空の `HitlDeps()` を作るため、受信者 allow-list（X-9a）と taint（X-9b）が app 経路では一切働かない

- **Location**: `patterns/hitl/src/patterns_hitl/harness.py:128`（`start`）。`harness.py:166`（`resume`）も同じ
- **CWE**: CWE-636（Not Failing Securely）、CWE-1188
- **Ingress**: `app.py:99`（`prompt`）→ `harness.py:128` → モデルが選ぶ `target_id`（`agent.py:139`）→ `agent.py:102`
- **Review**: `VALID`。R01–R12 はすべて PASS（R06・R08 は N/A）。
  - `HitlHarness` には deps を注入する口が無い（`__init__`、`harness.py:91-111`）。`customer_directory` は常に空になる。
  - その結果、`_known_recipient` は常に `True` を返し（`agent.py:102`）、`search_customer_context` は常に `"no record on file"` を返して `tainted` が立たない（`agent.py:85-88`）。
  - `/run` の prompt で「任意の `target_id` へ閾値以下の値引き」を指示すると、承認なし・受信者検査なしで実行される。閾値ゲート自体は機能しているため、失われるのは多層防御の 1 層である。
  - README はハーネスへの配線を別タスクと明記している（`patterns/hitl/README.md:157-162`）。
- **Viability**: `CONDITIONAL_VIABLE`
- **Score**: `(1 + 3) × 1.0 × 0.7 = 2.8`（**LOW**）
  - Impact 1: 多層防御の欠落。ツールは fake。
- **Fix**:
  - `HitlHarness.__init__` に `deps_factory: Callable[[], HitlDeps]`（またはセッション単位の deps）を追加し、`create_app` から注入できるようにする。
  - あわせて、`tainted` を `SessionRecord` に保存して `resume` で復元する（Dismissed #5 の潜在問題を同時に解消する）。

## Hardening notes（R02。いずれも LOW 以下でタスク化は任意）

- **`src/pydantic_ai_sandbox/api/routes/chat.py:113`**（#10）: `/chat` に認証もクライアント単位のレート制限も無い。1 リクエストのコストは上流の制限で抑えられている（8192 文字、`request_limit=25`、`total_tokens_limit=50_000`、timeout 30s。`config.py:138-140`）。ただし `mise.toml:349` は `0.0.0.0` で公開する。Hardening notes の中では価値が最も高い。`patterns/rate-limit` のミドルウェアをルートアプリに配線するか、ゲートウェイで認証とレート制限を課すこと。
- **`src/pydantic_ai_sandbox/api/routes/chat.py:157`**（#11）: `detail=str(exc)` が設定済みの上限値を返す。秘密ではないが、HITL の固定 detail（`_BUDGET_EXCEEDED_DETAIL`）と揃えるとよい。
- **`watsonx.py:303` / `litellm.py:265`**（#12）: provider 例外の文字列を `ModelAPIError` に埋め込んでいる。クライアントへは FastAPI 既定の 500（本文 `Internal Server Error`）しか返らず、src に `exception_handler` も無い。ただし Logfire の span には残る。LiteLLM や SDK の一部の例外がリクエストヘッダや資格情報の断片を含む可能性に備え、メッセージから URL の userinfo やキーらしき文字列を除去しておくのが無難。
- **`patterns/rate-limit/src/patterns_rate_limit/limiter.py:218`**（#13）: `redis://` と `rediss://` は 208-209 行で必ず `async+redis` に書き換わるため、ここには到達しない。到達するのは同期スキームの URI（例 `mongodb://user:pw@...`）だけで、その場合 userinfo がエラーメッセージに出る。`urllib.parse` でスキーム部分だけを表示するようにする。
- **`limiter.py:134-139`**（#14）: Redis 障害時にプロセスごとのメモリ計数へ劣化する設計（B4）。複数ワーカー構成では実効上限が「上限 × ワーカー数」に緩む。劣化中であることをメトリクスで露出するか、fail-closed を選べるオプションを設ける。
- **`src/pydantic_ai_sandbox/logging_setup.py:123-129`**（#15）: `LOG_SENSITIVE_PAYLOADS=true` にすると `scrubbing=False` になり、Logfire 既定の秘密パターン（password、api_key など）まで外れる。既定値は False で警告も出る。プロンプト本文だけを残したい場合は、`ScrubbingOptions(callback=...)` で既定パターンを維持する方式を検討する。
- **`patterns/hitl/src/patterns_hitl/audit.py:107-115`**（#16）: `Decision.message`（`app.py:132`）に長さ上限が無く、監査イベントにも `ToolDenied` 経由でモデルのコンテキストにも全文が入る。`max_length` を課す。構造化属性として記録されるので、行単位のログ偽装は起きない。
- **`patterns/hitl/src/patterns_hitl/audit.py:116-124`**（#2 関連）: `approved_with_override` はキー集合だけを記録する（R3.2 の設計どおり）。その結果、実行された値（上書き後の `target_id` や `amount_usd`）は監査から再構成できない。値のハッシュか、上書き前後の差分ハッシュを残すことを検討する。
- **`patterns/harness/src/patterns_harness/adapters/cedar.py:42-53`**（#17・#18）:
  - `user_role` は呼び出し側が渡す Cedar の `context` 値で、`resource_id` は監査専用（`pipeline.py:59`）。
  - 組み込み側が認証済み ID から `user_role` を導出しない限り、Cedar の permit（`policies/tool_access.cedar:7`）は自己申告になる。役割は principal エンティティの属性として、サーバー側でエンティティ（現状は `[]`、`cedar.py:88`）に供給するのが Cedar の定石。
  - **追加観察（候補外、信頼度 low）**: `forbid_unlisted_recipient` は `context.recipient_in_allowlist` に依存するが、この値は `ToolCallRequest.arguments` から来ており、`RESERVED_CEDAR_CONTEXT_KEYS` にも含まれない（テスト `tests/unit/test_cedar_authz.py:33` が arguments 経由で供給している）。`arguments` が LLM のツール引数をそのまま運ぶ用途なら、先行 HIGH（予約キー上書き）と同じ型の自己申告になる。組み込み側で計算する権威値として予約キー化することを検討する。
- **`src/pydantic_ai_sandbox/llm/providers/watsonx.py:200-205`**（#19）: `httpx.AsyncClient` は `_client` にメモ化され、モデルは `get_chat_agent` の `lru_cache(maxsize=1)`（`api/deps.py:51`）経由で 1 プロセスに 1 つしかできない。リークは起きないが、lifespan の shutdown で `aclose()` するとよい。
- **`patterns/hitl/src/patterns_hitl/agent.py:102`**（#3）: 空ディレクトリで fail-open になるのは、テストダブルとして文書化された挙動。本番向けの deps を注入できるようになった時点で、明示フラグ（`enforce_allowlist: bool`）で fail-closed に切り替えられるようにする。

## Dismissed

| # | Location | Claim / CWE | Status | 規則 / 理由 |
|---|----------|-------------|--------|-------------|
| 2 | `patterns/hitl/src/patterns_hitl/app.py:193` | `override_args` が元の引数と照合されない（CWE-20） | `FALSE_POSITIVE` | R05・R09: `override_args` はツールのスキーマ検証を通る（同梱の `pydantic_ai/_tool_execution.py:948-949`、`tool_manager.py:1729-1730`。`amount_usd` の `ge=0` も適用される）。承認者が引数を変えられるのは文書化された機能（`README.md:61`）。承認者が信頼できない点が問題の本体で、それは finding #1 の根本原因と同じ。 |
| 3 | `patterns/hitl/src/patterns_hitl/agent.py:102` | 空ディレクトリで allow-list が fail-open（CWE-636） | `FALSE_POSITIVE` | R10・R01: 関数は文書化された契約どおりに動く（`agent.py:98-101`）。欠陥があるのは空の deps を渡す呼び出し側 `harness.py:128` で、finding 「`HitlHarness` が常に空の `HitlDeps()`」に統合した。 |
| 5 | `patterns/hitl/src/patterns_hitl/harness.py:166` | resume で sticky な `tainted` がリセットされる（CWE-841） | `FALSE_POSITIVE` | R03: ハーネス経由ではディレクトリが常に空なので、`tainted` は `start` でも決して立たない（`agent.py:85-88`）。現行コードではトリガーできない。ディレクトリを配線した時点で顕在化する潜在問題（履歴には汚染済みのレコード本文が残るのに、フラグだけ消える）なので、上記 LOW finding の Fix に含めた。 |
| 10 | `src/pydantic_ai_sandbox/api/routes/chat.py:113` | `/chat` が未認証でレート制限も無い（CWE-306/770） | `FALSE_POSITIVE` | R07→R02: 1 リクエストのサイズとコストは上流の制限で抑えられている（`schemas/chat.py:52-56` で max 8192、`chat.py:145-153` で `UsageLimits` と timeout）。残るのは件数スロットリングの欠如という一般的な hygiene。Hardening notes の先頭に記載した。 |
| 11 | `src/pydantic_ai_sandbox/api/routes/chat.py:157` | `UsageLimitExceeded` のメッセージをそのまま返す（CWE-209） | `FALSE_POSITIVE` | R02: 漏れるのは全クライアント共通の設定上限値と、本人のトークン数だけで、秘密は含まれない。 |
| 12 | `src/pydantic_ai_sandbox/llm/providers/watsonx.py:303`、`litellm.py:265` | provider 例外の文字列が外部へ漏れる（CWE-209） | `FALSE_POSITIVE` | R12・R03: `/chat` は `ModelAPIError` を捕捉せず、FastAPI 既定の 500 は本文に詳細を含めない。src には `exception_handler` が無い（grep で確認）。出力先は運用者自身のログだけで、攻撃者に届く経路が無い。 |
| 13 | `patterns/rate-limit/src/patterns_rate_limit/limiter.py:218` | storage URI（Redis のパスワード）が `ValueError` に出る（CWE-532） | `FALSE_POSITIVE` | R12・R03: URI は運用者だけが設定する値。Redis URI は 208-209 行で async 化されるため 218 行に到達しない。 |
| 14 | `patterns/rate-limit/src/patterns_rate_limit/limiter.py:137` | Redis 障害時にメモリ計数へ黙って劣化する（CWE-693） | `FALSE_POSITIVE` | R03・R12: Redis 障害は攻撃者が直接起こせない前提条件。設計上の fail-soft（警告ログあり、`limiter.py:190-195`）で、プロセス単位の制限は維持される。 |
| 15 | `src/pydantic_ai_sandbox/logging_setup.py:123` | `LOG_SENSITIVE_PAYLOADS=true` でスクラブが全部外れる（CWE-532） | `FALSE_POSITIVE` | R12: 運用者だけが設定でき、既定は `False`（`config.py:130`）で、有効化時には警告が出る。 |
| 16 | `patterns/hitl/src/patterns_hitl/audit.py:113` | `denial_message` が監査へそのまま入る（CWE-117/532） | `FALSE_POSITIVE` | R04・R12: `logfire.info(..., **model_dump(mode="json"))` は構造化属性として記録するので、行単位の偽装は起きない。HITL の Logfire はスクラブ既定 ON（`observability.py:41`）。書き込まれるのは承認者自身の入力。 |
| 17 | `patterns/harness/src/patterns_harness/adapters/cedar.py:42` | `resource_id` が Cedar に渡らない（CWE-863） | `FALSE_POSITIVE` | R05・R01・R12: ポリシーとスキーマは設計上ツール単位で（`policies/tool_access.cedar`）、リソース単位の認可を求める要件は無い。`resource_id` は監査専用（`pipeline.py:59`）。リポジトリ内に HTTP の入口が無い。（prior: 同じ `cedar.py:42-47` の HIGH「context 上書き」は `cedar.py:76` と `models.py:77-83` の予約キー拒否で解消済み。今回の主張とは別件） |
| 18 | `patterns/harness/src/patterns_harness/domain/models.py:68` | 呼び出し側が渡す `user_role` を Cedar が信頼する（CWE-639） | `FALSE_POSITIVE` | R01・R12: ライブラリ契約として、ID は組み込み側が供給する前提。リポジトリ内で `ToolCallRequest` を組み立てるのはテストだけで、信頼できない値を渡す呼び出し元は存在しない。Hardening notes に記載した。 |
| 19 | `src/pydantic_ai_sandbox/llm/providers/watsonx.py:200` | 遅延生成した `httpx.AsyncClient` が閉じられない（CWE-404） | `FALSE_POSITIVE` | R03・R07: クライアントは `_client` にメモ化され（`watsonx.py:175-176`）、エージェントも `lru_cache(maxsize=1)` なので 1 プロセスに 1 つしかできない。リクエストごとのリークは起きない。 |
