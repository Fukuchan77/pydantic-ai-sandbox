"""End-to-end ``POST /chat`` against a running MLX server (macOS, opt-in).

Skipped unless ``RUN_INTEGRATION_MLX=1``. Start the server first with
``mise run mlx:serve``. An unreachable server is a failure, not a skip.
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from pydantic_ai_sandbox.api.deps import get_chat_agent
from pydantic_ai_sandbox.config import get_settings
from pydantic_ai_sandbox.main import create_app
from pydantic_ai_sandbox.schemas.chat import ChatResponse

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_INTEGRATION_MLX") != "1",
    reason="RUN_INTEGRATION_MLX=1 required to opt into the real MLX server lane.",
)


def test_post_chat_against_real_mlx_server_calls_the_tool() -> None:
    """The model calls ``search_kb`` and returns a schema-valid ``ChatResponse``."""
    get_settings.cache_clear()
    get_chat_agent.cache_clear()
    assert get_settings().llm_provider == "mlx", "set LLM_PROVIDER=mlx for this lane"

    with TestClient(create_app()) as client:
        response = client.post(
            "/chat",
            json={
                "message": "search_kb ツールで 'pydantic-ai-v2' を調べて、簡潔に答えてください。"
            },
        )

    assert response.status_code == 200, response.text[:500]
    parsed = ChatResponse.model_validate(response.json())
    assert parsed.answer.strip()
    assert parsed.sources, "the model did not call search_kb"
