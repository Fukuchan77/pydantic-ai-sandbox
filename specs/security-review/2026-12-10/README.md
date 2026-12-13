# Security review 2026-12-10 (main @ f75fde6)

- [threat-model.md](threat-model.md) — whole-repo threat model (`Intent: PRODUCTION`).
- [security-review.md](security-review.md) — triage report (static analysis only): 4 MEDIUM, 2 LOW, hardening notes, dismissed claims.

`.sdd/` is git-ignored by design (see [AGENTS.md](../../../AGENTS.md)), so the review inputs live here, where specs can link to them.

## Disposition

All six findings are fixed by [spec 013 Addendum 2026-12-10](../../archive/013-agentic-ai-security/spec.md) (Req 10–13).

| Finding | Severity | Fix | Req |
|---|---|---|---|
| `/resume` self-approval | MEDIUM | `Authenticator` DI, requester stored, approver role + requester != approver | 10 |
| `SessionStore` unbounded | MEDIUM | consumed deleted, TTL, max entries (oldest-first eviction) | 11 |
| HITL `RunRequest.prompt` unbounded | MEDIUM | `HitlSettings.max_prompt_chars` (8192) | 12.1 |
| SSE `RunRequest.query` unbounded | MEDIUM | `max_length=8192` | 12.3 |
| SSE `error` event leaks exception text | LOW | fixed `run failed` + correlation id, detail to logger/span | 12.4 |
| `HitlHarness` always empty `HitlDeps` | LOW | `deps_factory`; `tainted` persisted in `SessionRecord` and restored on resume | 13 |

Also taken from the hardening notes: `Decision.message` capped at 1024 chars (Req 12.2); audit events carry approver/requester subjects (Req 10.5).

## Hardening notes left as follow-ups

| Note | Why not done here |
|---|---|
| Root `/chat` rate limit via `patterns/rate-limit` | That lane is a separate Python 3.15 verification lane and `patterns/` forbids vendoring (AGENTS.md, Principle III); wiring it into the root app needs an ADR on how the root consumes it. |
| Cedar `recipient_in_allowlist` as a reserved key | It is currently supplied through `ToolCallRequest.arguments` and a test relies on that; reserving it needs an authoritative field on `ToolCallRequest` fed by the embedder. |
| Cedar principal attributes / `user_role` from authenticated identity | Library contract: the embedder supplies identity. Needs a design note in `patterns/harness/README.md`. |
| `chat.py:157` `detail=str(exc)`, provider exception scrubbing (#11, #12, #13) | Dismissed as false positives; alignment only. |
| Rate-limit degraded-mode metric / fail-closed option (#14) | Design change in the rate-limit lane. |
| `LOG_SENSITIVE_PAYLOADS` keeping default scrub patterns (#15) | Needs a Logfire `ScrubbingOptions` check. |
| Audit of override values via hash (#2 related) | Conflicts with spec 013 R3.2/3.3 (keys only); needs a spec decision. |
| `enforce_allowlist` flag so an empty directory can fail closed (#3) | Becomes meaningful once production wiring of `deps_factory` exists. |
| Close the watsonx `httpx.AsyncClient` on shutdown (#19) | No leak today. |
