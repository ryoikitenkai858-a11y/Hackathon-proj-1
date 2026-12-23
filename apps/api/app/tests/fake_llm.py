"""Test-only scripted LLM double (never used on the live path)."""
from __future__ import annotations

from typing import Any


class ScriptedLLM:
    """Returns queued JSON responses; records call count."""

    def __init__(self, responses: list[dict[str, Any]] | None = None):
        self._responses = list(responses or [])
        self.calls = 0

    @property
    def available(self) -> bool:
        return True

    async def complete_json(
        self, prompt: str, *, system: str | None = None, tier: str = "fast"
    ) -> dict[str, Any]:
        self.calls += 1
        if not self._responses:
            raise RuntimeError("ScriptedLLM exhausted")
        return self._responses.pop(0)
