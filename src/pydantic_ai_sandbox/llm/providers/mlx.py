"""MLX provider builder — an optional, macOS-only local server.

The app only speaks HTTP to an OpenAI-compatible server (``mlx_lm.server`` or
``vllm-mlx``, started with ``mise run mlx:serve``); nothing MLX is a dependency of
this project.

``OllamaProvider`` cannot be reused for it. ``OllamaModel`` asks for native JSON-schema
output (``response_format``), which ``mlx_lm.server`` silently ignores, so the profile
here keeps structured output on the tool-call path and never forces ``tool_choice``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.providers.openai import OpenAIProvider

if TYPE_CHECKING:
    from pydantic_ai.models import Model

    from pydantic_ai_sandbox.config import Settings

__all__ = ["_build_mlx"]

# The local servers take no key. A fixed placeholder keeps the SDK from reading
# ``OPENAI_API_KEY`` and sending a real credential to whatever listens on the port.
_PLACEHOLDER_API_KEY = "mlx-local"


def _build_mlx(settings: Settings) -> Model:
    """Construct a ``Model`` for the local MLX server from typed settings.

    Args:
        settings: Frozen runtime settings; ``mlx_model_name`` is non-optional at
            this point because Settings' validator rejected the missing case.

    Returns:
        A ``pydantic_ai.models.Model``. No network I/O happens here.

    Raises:
        TypeError: If ``mlx_model_name`` is unexpectedly ``None``.
    """
    if settings.mlx_model_name is None:
        msg = "mlx_model_name is None at _build_mlx time — Settings should have rejected this."
        raise TypeError(msg)

    return OpenAIChatModel(
        model_name=settings.mlx_model_name,
        provider=OpenAIProvider(
            base_url=str(settings.mlx_base_url),
            api_key=_PLACEHOLDER_API_KEY,
        ),
        profile=ModelProfile(
            supports_json_schema_output=False,
            supports_json_object_output=False,
            supports_forced_tool_choice=False,
        ),
    )
