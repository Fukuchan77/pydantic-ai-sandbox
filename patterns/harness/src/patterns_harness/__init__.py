"""Root package for the Agentic AI harness verification lane.

Intentionally exports nothing so callers cannot bypass the one-way 4-layer
dependency contract enforced by import-linter (orchestration -> adapters ->
guards -> domain).
"""

__all__: list[str] = []
