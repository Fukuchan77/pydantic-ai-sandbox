"""``build_chat_agent`` takes structured output over a tool call, on every provider.

``/chat`` always sends the ``search_kb`` tool. Asking for native JSON-schema output
(``response_format``) on the same request fails on current Ollama: the llama.cpp
backend rejects it with HTTP 400, and the MLX backend constrains the answer to JSON so
the model never calls the tool. ``FallbackModel`` also has no profile to read an output
mode from. A ``httpx2.MockTransport`` stands in for the Ollama daemon.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import httpx2
import pytest
from pydantic_ai.providers import _openai_compatible

from pydantic_ai_sandbox.agents.chat_agent import build_chat_agent
from pydantic_ai_sandbox.config import get_settings

if TYPE_CHECKING:
    from collections.abc import Iterator

    from tests.conftest import SettingsFactory


DUMMY_OLLAMA_MODEL = "dummy-ollama-model"


@pytest.fixture(autouse=True)
def _fresh_settings_cache() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _final_result() -> httpx2.Response:
    arguments = json.dumps({"answer": "ok", "sources": []})
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 0,
            "model": DUMMY_OLLAMA_MODEL,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {"name": "final_result", "arguments": arguments},
                            }
                        ],
                    },
                }
            ],
        },
    )


@pytest.mark.parametrize(
    "env",
    [{"LLM_PROVIDER": "ollama"}, {"LLM_PROVIDER": "fallback", "FALLBACK_ORDER": "ollama"}],
)
async def test_ollama_request_uses_tool_output_without_response_format(
    settings_factory: SettingsFactory,
    monkeypatch: pytest.MonkeyPatch,
    env: dict[str, str],
) -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return _final_result()

    monkeypatch.setattr(
        _openai_compatible,
        "create_async_httpx2_client",
        lambda: httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    settings_factory(OLLAMA_MODEL_NAME=DUMMY_OLLAMA_MODEL, **env)

    result = await build_chat_agent().run("hello")

    assert result.output.answer == "ok"
    (request,) = requests
    body = json.loads(request.content)
    assert "response_format" not in body
    assert {t["function"]["name"] for t in body["tools"]} == {"search_kb", "final_result"}
