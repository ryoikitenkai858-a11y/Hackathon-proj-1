"""LLM client abstraction with graceful degradation (spec §0 rule 3).

Stage modules (query_processor, contextual headers, CRAG grader, entailment)
accept ``llm: LLMClient | None``. When no API key is configured or LiteLLM is
not installed, stages must log a clear warning and fall back cleanly to
deterministic behavior — never fake a model response on the live path.

LiteLLM itself is wired in Phase 3; the protocol is defined here so Phase 2
stages can be tested with a scripted fake.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Protocol, runtime_checkable

logger = logging.getLogger(__name__)


class LLMUnavailableError(RuntimeError):
    """Raised when a stage requires an LLM but none is configured."""


@runtime_checkable
class LLMClient(Protocol):
    """Minimal chat interface used by RAG stages."""

    @property
    def available(self) -> bool: ...

    async def complete_json(
        self, prompt: str, *, system: str | None = None, tier: str = "fast"
    ) -> dict[str, Any]:
        """Return a parsed JSON object from the model (structured output)."""
        ...


class NullLLM:
    """Explicitly-unset LLM. ``available`` is False so stages degrade."""

    @property
    def available(self) -> bool:
        return False

    async def complete_json(
        self, prompt: str, *, system: str | None = None, tier: str = "fast"
    ) -> dict[str, Any]:
        raise LLMUnavailableError(
            "No LLM configured (set GEMINI_API_KEY / OPENROUTER_API_KEY / ...)."
        )


class LiteLLMClient:
    """Tiered LiteLLM router (spec §4). Imported lazily so Phase 2 installs
    without the heavy litellm dependency still boot."""

    def __init__(self, fast_model: str, heavy_model: str, timeout_s: float = 30.0):
        self._fast_model = fast_model
        self._heavy_model = heavy_model
        self._timeout_s = timeout_s
        self._litellm = None
        try:
            import litellm  # type: ignore

            self._litellm = litellm
        except ImportError:
            logger.warning("litellm not installed — LLM stages will degrade")

    @property
    def available(self) -> bool:
        return self._litellm is not None

    async def complete_json(
        self, prompt: str, *, system: str | None = None, tier: str = "fast"
    ) -> dict[str, Any]:
        if self._litellm is None:
            raise LLMUnavailableError("litellm is not installed")
        from app.agents.llm_router import span  # local: avoids import cycles

        model = self._fast_model if tier == "fast" else self._heavy_model
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        # Langfuse trace (spec §12) — no-op when LANGFUSE keys are absent
        async with span(
            "llm.complete_json",
            tier=tier,
            model=model,
            prompt_chars=len(prompt),
        ):
            response = await self._litellm.acompletion(
                model=model,
                messages=messages,
                temperature=0.0,
                timeout=self._timeout_s,
            )
        content = response.choices[0].message.content or ""
        return extract_json_object(content)


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse the first JSON object in a model response (tolerates code fences)."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else None
    if candidate is None:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"no JSON object found in LLM response: {text[:200]}")
        candidate = text[start : end + 1]
    return json.loads(candidate)
