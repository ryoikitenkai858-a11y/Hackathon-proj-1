"""Tiered LLM router + Langfuse hooks (spec §4, §7).

TIER_HEAVY — reasoning, curriculum DAG, VLM parse, Feynman grading
TIER_FAST   — query rewrite, contextual headers, CRAG grader, glossary

Model names come purely from env (`LLM_HEAVY_MODEL`, `LLM_FAST_MODEL`,
`VLM_MODEL`). Langfuse instrumentation is a no-op when keys are absent.
"""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from typing import Any

from app.config import settings

logger = logging.getLogger(__name__)

TIER_HEAVY = "heavy"
TIER_FAST = "fast"

_trace_enabled = False


def _init_langfuse() -> None:
    global _trace_enabled
    if settings.langfuse_public_key and settings.langfuse_secret_key:
        try:
            from langfuse import Langfuse  # type: ignore

            _client = Langfuse(
                public_key=settings.langfuse_public_key,
                secret_key=settings.langfuse_secret_key,
                host=settings.langfuse_host,
            )
            globals()["_langfuse"] = _client
            _trace_enabled = True
            logger.info("Langfuse tracing enabled")
        except ImportError:
            logger.warning("langfuse not installed — tracing disabled")
    else:
        logger.info("LANGFUSE keys absent — tracing is a no-op")


@asynccontextmanager
async def span(name: str, **metadata: Any):
    """Traced span around an LLM/agent call (no-op without Langfuse)."""
    started = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        if _trace_enabled:
            try:
                client = globals().get("_langfuse")
                if client is not None:
                    client.trace(name=name).span(
                        name=name, metadata={**metadata, "latency_ms": elapsed_ms}
                    ).end()
            except Exception as exc:  # never break the request for telemetry
                logger.debug("langfuse span failed: %s", exc)


def model_for_tier(tier: str) -> str:
    return settings.llm_heavy_model if tier == TIER_HEAVY else settings.llm_fast_model


_init_langfuse()
