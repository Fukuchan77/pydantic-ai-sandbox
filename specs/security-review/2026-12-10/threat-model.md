Base: f75fde6ad49f58395e50a84fdd04724b9e29434f

# Threat Model — whole repository (`main`, full-repo audit 2026-12-10)

Rebuilt from scratch: the previous model (base `7ef2165`) covered only
`patterns/harness/`, and harness / root-app files have changed since.

## 1. System Overview

- **Root app** (`src/pydantic_ai_sandbox/`): FastAPI service, entry
  `pydantic_ai_sandbox.main:app` (`main.py:119`), routes `GET /healthz`
  (`api/routes/health.py:32`) and `POST /chat` (`api/routes/chat.py:113`).
  `ModelFactory` (`llm/factory.py`) routes to Ollama / watsonx (SDK or LiteLLM)
  / Anthropic stub / Bedrock stub / FallbackModel. Logfire observability
  (`logging_setup.py`). Config via env (`config.py`).
- **HITL lane** (`patterns/hitl/src/patterns_hitl/`): FastAPI app factory
  `create_app` (`app.py:275`) with `POST /run`, `POST /resume`; in-memory
  `SessionStore` (`store.py`); `HitlHarness` (`harness.py`); support agent
  with money-moving tools (`agent.py`); audit trail (`audit.py`).
- **SSE lane** (`patterns/sse/src/patterns_sse/`): FastAPI app factory
  `create_app` (`app.py:125`) with `POST /sse/runs` streaming agent events.
- **Rate-limit lane** (`patterns/rate-limit/src/patterns_rate_limit/`): ASGI
  middleware + `RateLimiter` over `limits` storage (Redis → memory fallback).
- **Harness lane** (`patterns/harness/src/patterns_harness/`): Cedar authz,
  approval gate, cumulative guard, MCP pin verifier, PII masker, hash-chained
  Postgres audit ledger, file checkpoint store, `HarnessPipeline`.
- **Other lanes** (`patterns/{rag,deep-research,frameworks/*,contracts}`):
  library code driven by injected models / search providers; no HTTP surface.
- **CI** (`.github/workflows/*.yml`): lint/test, CodeQL, pip-audit, gitleaks,
  dependency review; live-model workflows are `workflow_dispatch` only.

## 2. Deployment Intent

Intent: PRODUCTION

Fail-safe rule: the repo ships runtime entry points under `src/`
(`main.py:119`, uvicorn dependency in `pyproject.toml`), externally reachable
HTTP endpoints, and installable packages; credentials (watsonx API key,
Logfire token) are `STANDARD` assets. Conditions 1–5 for
`SAMPLE_OR_TEST_ONLY` do not hold. Note for Stage 4: the `patterns/*` app
factories have no module-level app / console script — only tests and gated
integration lanes call them, so their findings lean `CONDITIONAL_VIABLE`.

## 3. Trust Boundaries

1. **Root HTTP ingress** — `POST /chat` body `ChatRequest.message`
   (`src/pydantic_ai_sandbox/schemas/chat.py:52`, max 8192 chars) →
   `agent.run` (`api/routes/chat.py:151`). No authn, no rate limit.
2. **HITL HTTP ingress** — `RunRequest.prompt`
   (`patterns/hitl/src/patterns_hitl/app.py:99`), `ResumeRequest.session_id` /
   `decisions` incl. `override_args`, `message` (`app.py:125-174`) →
   `store.claim` / `harness.resume` (`app.py:245-267`). No authn.
3. **SSE HTTP ingress** — `RunRequest.query`
   (`patterns/sse/src/patterns_sse/app.py:68`) → `source.stream`
   (`app.py:99`); errors serialized to client (`app.py:118`).
4. **LLM output → tool execution** — model-chosen tool args in HITL tools
   (`patterns/hitl/src/patterns_hitl/agent.py:78-154`) and root `search_kb`
   (`src/pydantic_ai_sandbox/agents/chat_agent.py:66`); model-generated
   `sources` (`api/routes/chat.py:72`).
5. **Tool output → model context** — customer records
   (`patterns/hitl/src/patterns_hitl/agent.py:85-89`), search results in
   deep-research.
6. **Harness tool-call ingress** — `ToolCallRequest` / `McpToolDefinition`
   (`patterns/harness/src/patterns_harness/domain/models.py`) →
   `HarnessPipeline.evaluate` (`orchestration/pipeline.py:73`).
7. **Env / config readers** — `src/pydantic_ai_sandbox/config.py`,
   `patterns/hitl/src/patterns_hitl/settings.py:14`, rate-limit storage URI
   (`patterns/rate-limit/src/patterns_rate_limit/limiter.py:205`).
8. **Outbound provider HTTP** — watsonx SDK client
   (`src/pydantic_ai_sandbox/llm/providers/watsonx.py:196-216`), LiteLLM,
   Ollama; provider error text propagated (`watsonx.py:303`, `litellm.py:265`).
9. **CI / supply chain** — `.github/workflows/*.yml`, `uv.lock` files.

## 4. Threat Actors & Vectors

- **Unauthenticated network client**: reaches 1, 2, 3 (and through them 4, 5).
  Vectors: prompt injection, self-approval of gated tools, resource/cost
  exhaustion, error-message information disclosure.
- **Prompt-injected LLM / poisoned customer record**: reaches 4, 5, 6.
  Vectors: excessive agency (money-moving tools), recipient substitution.
- **Compromised MCP server**: reaches 6 (rug-pull of tool definitions).
- **Operator misconfiguration**: reaches 7 (secret-bearing URIs, scrubbing off).
- **Supply-chain / CI actor**: reaches 9.

## 5. High-Risk Assets

- **Tool-execution authorization (HITL approval gate, harness Cedar + approval
  gate)**: `CRITICAL` — bypass moves money / escalates without a human.
- **Provider credentials (watsonx API key, Logfire token, Redis URI password)**:
  `STANDARD`.
- **LLM provider spend / availability (`/chat`, `/run`, `/sse/runs`)**: `STANDARD`.
- **Audit trail integrity & PII confidentiality (HITL audit, harness ledger)**:
  `CRITICAL`.
- **Prompts / tool I/O in telemetry**: `STANDARD`.
- **CI / supply-chain integrity**: `STANDARD`.
