"""``ChatAgent`` factory and ``search_kb`` tool stub.

Builds the Pydantic AI V2 :class:`Agent` that backs the ``/chat``
endpoint. Two concrete decisions live here:

1. ``search_kb`` is defined at module level (not as a closure inside
   :func:`build_chat_agent`) and registered via the ``tools=[...]``
   constructor kwarg. Module-level definition gives the unit test
   (``tests/unit/test_chat_agent_tool.py``) a stable import target for
   :func:`inspect.signature` checks; constructor-time registration
   keeps the production path identical to the testing path so the same
   agent shape is exercised in both.

2. The factory accepts an optional ``model`` parameter so callers (and
   tests) can inject a substitute without going through
   :func:`agent.override`. ``override`` remains the right tool for
   ``with``-block-scoped swaps inside an existing agent; ``model=...``
   on the factory is the DI seam for "build a fresh agent with this
   model from the start", which is what the FastAPI ``Depends`` path
   needs once T9.3 wires the route.

Boundary rules from its module contract:

* The agent produces structured ``ChatResponse`` output only — that
  matches "at least one structured field" requirement and
  drives the V2 ``output_type`` coercion path wants exercised.
* No HTTP routing or Logfire span emission lives here. ``instrument_
  pydantic_ai`` handles span emission automatically; the route
  layer handles request shaping.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic_ai import Agent, RunContext

from pydantic_ai_sandbox.llm import get_model
from pydantic_ai_sandbox.schemas.chat import ChatResponse

if TYPE_CHECKING:
    from pydantic_ai.models import Model

__all__ = ["build_chat_agent", "search_kb"]


_INSTRUCTIONS = (
    "あなたはユーザーの質問に答える日本語アシスタントです。"
    "回答は必ず ChatResponse スキーマに従い、"
    "`answer` フィールドに自然言語の回答を、"
    "`sources` フィールドに参照した知識ベース項目の識別子リストを記載してください。"
    "知識ベース検索が必要な場合は `search_kb` ツールを呼び出してから回答してください。"
    "スキーマから外れたフィールドを生成してはいけません。"
)
"""Agent system prompt.

Encoded in Japanese to match the project language (CLAUDE.md / spec.json
``language: ja``). The literal pinning of ``ChatResponse`` field names
inside the prompt is intentional — it gives the model a concrete schema
to mirror, reducing the rate at which it generates unexpected keys that
would trip the 5xx path.
"""


def search_kb(_ctx: RunContext[None], query: str) -> list[str]:
    """Look up knowledge-base entries relevant to a query.

    Returns a list of knowledge-base identifiers; cite any you use in the
    `sources` field of your reply.

    Args:
        _ctx: Pydantic AI run context (unused by this tool's own logic).
        query: The search string to look up.

    Returns:
        A list of matching knowledge-base identifiers.
    """
    # DEV-ONLY STUB (not sent to the model - this comment, unlike the
    # docstring above, never becomes part of the tool's model-facing
    # description; see "Writing tools for agents" on keeping a tool's
    # description limited to its actual behavior): the MVP ships no real
    # retrieval backend (out of scope per the stated scope), so this
    # returns a single deterministic placeholder id echoing `query` back,
    # rather than performing a real lookup. The `RunContext` first-parameter
    # form (vs. `@agent.tool_plain`) is required for the `@agent.tool`
    # registration path to route correctly, and is the future seam for
    # threading real deps through once retrieval ships. The `list[str]`
    # return shape is load-bearing: `test_chat_agent_tool.py` asserts it
    # directly via `inspect`.
    return [f"kb-stub:{query}"]


def build_chat_agent(model: Model | None = None) -> Agent[None, ChatResponse]:
    """Construct the chat agent backing ``POST /chat``.

    Args:
        model: Optional model override. When ``None`` (the production
            path) the model is resolved via
            :func:`pydantic_ai_sandbox.llm.get_model`, which reads
            ``Settings.llm_provider``. Tests pass ``TestModel()`` /
            ``FunctionModel(...)`` directly to keep the run network-free.

    Returns:
        A fully-configured :class:`Agent` with :func:`search_kb` registered as
        the single MVP tool. The output type is :class:`ChatResponse`, which
        pydantic-ai collects through a tool call. Native JSON-schema output
        (``response_format``) is deliberately not requested: sent together with
        a tool, current Ollama either rejects it (llama.cpp backend, HTTP 400)
        or never calls the tool (MLX backend).
    """
    resolved = model if model is not None else get_model()
    # ``deps_type=type(None)`` is load-bearing for pyright strict: the
    # ``Agent.__init__`` default is ``object``, which does not satisfy
    # the ``Agent[None, ...]`` type-arg annotation we declare in the
    # return type. Passing ``type(None)`` realigns the runtime ``deps_type``
    # field with the static ``AgentDepsT`` parameter so the overload
    # resolver picks the ``deps_type=None`` flavour.
    return Agent[None, ChatResponse](
        model=resolved,
        output_type=ChatResponse,
        instructions=_INSTRUCTIONS,
        deps_type=type(None),
        tools=[search_kb],
    )
