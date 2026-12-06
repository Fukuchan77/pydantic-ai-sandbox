# 015-harness-design-verification

## Project Description

承認者 `Fukuchan77` が持ち込んだ Agentic AI ハーネス設計書(OSS・ローカル実行中心、Python 主軸、6 層)のうち、ハブ `vaz-agentic-ai-next` に無い 5 項目を、本リポジトリ(Python ベータ検証レーン)で先に検証する。差分レビューと採否は、ハブの `docs/agentic-harness-design-review.md` と `docs/adr/0011-harness-design-intake.md`(Proposed)が持つ。本 spec はその検証側である。

結果は、ハブの `docs/dependency-policy.md` §8.2 の手順(1 項目 1 PR、検証記録へのリンク付き、設定ファイルのコピー禁止)でだけハブへ届く。本リポジトリの `patterns/hitl`(pydantic-ai v2 `DeferredToolRequests` ベースの停止・承認・再開設計。インメモリ実装であり DBOS は将来課題)を参照しつつ、Constitution Principle IV / NFR-3 に従い独立レーン `patterns/harness/` で検証し、`patterns/` の他レーンは広げない。散文は日本語、識別子・パス・コードは英語。

### 前提として確認した事実(2026-12-05)

- ハブの耐久実行は Inngest(ハブ ADR-0005)で、設計書は DBOS を前提にしている。本リポジトリの `patterns/hitl` はインメモリ実装(`InMemorySessionStore`)であり、DBOS 統合は `patterns/hitl/README.md` に将来課題として記載のみ(未実装)。DBOS への置き換えはハブ ADR-0011 で採らないと提案しており、本 spec は置き換えを検証しない。
- 設計書の版指定(Python 3.12、pydantic-ai 0.1、LiteLLM 1.65 など)は現行の lock と合わない。本 spec は現行 lock で検証し、設計書の版には従わない。
- 設計書が挙げる外部事実(CVE、ツールの版、各社の事例)は未検証である。取り込み時に一次情報で再検証する。

---

## Requirements

既定の主語は THE sandbox。

### Requirement 1: Cedar による引数レベル認可(H-1)

1.1 The sandbox SHALL evaluate tool-call authorization with `cedarpy` against a typed schema, using policies stored as plain text under `patterns/harness/policies/`.
1.2 WHEN a `forbid` rule matches, THE decision SHALL be DENY regardless of any `permit`, and the deny reason SHALL be recorded.
1.3 The sandbox SHALL fail closed when a policy or the schema is invalid or the evaluator raises.
1.4 The sandbox SHALL show, with tests, whether the policy layer can sit beside the existing `needsApproval`-style approval gate without replacing it (the hub keeps two independent gates).

### Requirement 2: 時間窓の累積ガード(H-2)

2.1 The sandbox SHALL reject a call when the sum or the count of the same user's calls to the same tool inside a time window would exceed a configured limit, even if each call is under the per-call limit (split-to-evade).
2.2 The sandbox SHALL take the clock through an injected `now` callable, and SHALL NOT call the system clock inside the guard.
2.3 The limit check and the history write SHALL be atomic (no read-then-write race between concurrent calls); a test SHALL prove it.

### Requirement 3: MCP ツール定義のピン留め(H-3)

3.1 The sandbox SHALL compute a canonical SHA-256 over a tool's `name`, `description` and `inputSchema`, and SHALL block a call when the hash differs from a committed pin or no pin exists.
3.2 A one-character change in `description` SHALL change the hash and SHALL be blocked (rug-pull test).

### Requirement 4: ハッシュ連鎖の監査台帳(H-4)

4.1 The sandbox SHALL append audit events to a table in which each row stores the previous row's hash and its own hash, and SHALL provide a verifier that detects an edited, removed or reordered row.
4.2 The application database role SHALL have no UPDATE, DELETE or TRUNCATE on the table; a test against a real PostgreSQL SHALL prove it.
4.3 The sandbox SHALL mask raw PII patterns before append and SHALL refuse the write when a raw pattern remains (fail closed).
4.4 This ledger is a verification of the format only. The hub's single-writer rule (the database is written by TypeScript) is not changed by this spec; whether and how the hub adopts a ledger is decided in the hub's ADR-0011.

### Requirement 5: 層境界テスト(H-5)

5.1 The sandbox SHALL enforce a one-way layer dependency contract on `patterns/harness/` with `import-linter` and SHALL run it in the aggregate gate.
5.2 The sandbox SHALL include a case where a reverse import makes the contract fail.

### Requirement 6: 取り込み記録

6.1 For each of H-1〜H-5 the sandbox SHALL leave a verification record (versions, commands and results, the gap it closes) under `docs/`, in the format of `docs/hub-intake-2026-10.md`.
6.2 A record SHALL state the hub-side constraint it was checked against (for example the single-writer rule, `RECIPIENT_ALLOWLIST`, or ADR-0001) and whether that constraint is lifted.

## Non-Functional Requirements

- NFR-1: 新しい依存は、`uv.lock` で解決した版を record に書き、`pip-audit` を通す。インストールスクリプトを持つ依存は許可の判断を残す。
- NFR-2: テストは決定論で、ネットワークを使わない(PostgreSQL は R4.2 の実機テストだけが使い、既存の統合レーンの扱いに合わせる)。
- NFR-3: `patterns/harness/` は `patterns/` の他レーンと独立した uv プロジェクトにし、ルートの依存を増やさない。

## Out of Scope

- DBOS から Inngest への置き換え、またはその逆。
- Kata・gVisor・MinIO の WORM アーカイブ(本番インフラの話で、本レーンの範囲外)。
- TypeScript 版(`@cedar-policy/cedar-wasm` など)。H-1 が固まった後に `next-agentic-stack` で試す。
