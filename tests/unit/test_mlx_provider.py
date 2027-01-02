"""The optional ``mlx`` provider: an MLX server on macOS behind the OpenAI-compatible API.

``mlx_lm.server`` reads neither ``response_format`` nor ``tool_choice``, so structured
output has to travel as a tool call. A ``httpx2.MockTransport`` stands in for the server.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import httpx2
import pytest
from pydantic import ValidationError
from pydantic_ai.providers import _openai_compatible

from pydantic_ai_sandbox.agents.chat_agent import build_chat_agent
from pydantic_ai_sandbox.config import get_settings

if TYPE_CHECKING:
    from collections.abc import Iterator

    from tests.conftest import SettingsFactory


DUMMY_MODEL = "dummy-org/dummy-mlx-model"


@pytest.fixture(autouse=True)
def _fresh_settings_cache() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _tool_call(name: str, arguments: dict[str, object]) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 0,
            "model": DUMMY_MODEL,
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
                                "function": {"name": name, "arguments": json.dumps(arguments)},
                            }
                        ],
                    },
                }
            ],
        },
    )


async def test_chat_round_trip_uses_tool_output(
    settings_factory: SettingsFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", "https://openai.invalid/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-be-sent")
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return _tool_call("final_result", {"answer": "ok", "sources": []})

    monkeypatch.setattr(
        _openai_compatible,
        "create_async_httpx2_client",
        lambda: httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    settings_factory(LLM_PROVIDER="mlx", MLX_MODEL_NAME=DUMMY_MODEL)

    result = await build_chat_agent().run("hello")

    assert result.output.answer == "ok"
    (request,) = requests
    assert str(request.url) == "http://localhost:8080/v1/chat/completions"
    assert "must-not-be-sent" not in request.headers["authorization"]
    body = json.loads(request.content)
    assert body["model"] == DUMMY_MODEL
    assert "response_format" not in body
    assert body.get("tool_choice") != "required"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert {t["function"]["name"] for t in body["tools"]} == {"search_kb", "final_result"}


def test_mlx_requires_model_name(settings_factory: SettingsFactory) -> None:
    with pytest.raises(ValidationError, match="MLX_MODEL_NAME"):
        settings_factory(LLM_PROVIDER="mlx")


def test_mlx_is_rejected_in_fallback_order(settings_factory: SettingsFactory) -> None:
    with pytest.raises(ValidationError, match="mlx cannot be a FALLBACK_ORDER member"):
        settings_factory(
            LLM_PROVIDER="fallback",
            FALLBACK_ORDER="ollama,mlx",
            MLX_MODEL_NAME=DUMMY_MODEL,
        )
