"""Shared FastAPI dependencies — repository, LLM, embedder, vector store.

Live defaults come from settings; tests override via
`app.dependency_overrides[get_repository] = InMemoryRepository()` etc., so the
identical service code runs against Postgres in production and in-memory in
unit tests (no silent fallbacks on the live path).
"""
from __future__ import annotations

import logging
from functools import lru_cache

from app.config import settings

logger = logging.getLogger(__name__)


def get_repository():
    """Repository singleton — REPOSITORY=memory for explicit local dev."""
    from app.repositories.memory import build_repository

    return _repo_cache()


@lru_cache
def _repo_cache():
    from app.repositories.memory import build_repository

    return build_repository()


def get_llm():
    """LLM client: LiteLLM when keys are configured, NullLLM otherwise."""
    has_key = any(
        [
            settings.gemini_api_key,
            settings.openrouter_api_key,
            settings.groq_api_key,
            settings.openai_api_key,
        ]
    )
    if has_key:
        from app.rag.llm_client import LiteLLMClient

        client = LiteLLMClient(
            fast_model=settings.llm_fast_model, heavy_model=settings.llm_heavy_model
        )
        if client.available:
            return client
        logger.warning("LLM keys set but litellm missing — LLM stages degrade")
    from app.rag.llm_client import NullLLM

    return NullLLM()


def get_embedder():
    from app.rag.embeddings import get_embedder as factory

    return factory()


_store_cache = None


def get_vector_store():
    """Vector store singleton — Qdrant live; `VECTOR_STORE=memory` selects the
    in-memory twin explicitly for local dev (mirrors REPOSITORY, never a
    silent fallback). Tests override this dependency."""
    global _store_cache
    if _store_cache is None:
        import os

        if os.environ.get("VECTOR_STORE", "qdrant").lower() == "memory":
            from app.rag.vector_store import InMemoryVectorStore

            logger.warning("VECTOR_STORE=memory — in-memory store (local dev)")
            _store_cache = InMemoryVectorStore()
        else:
            from app.rag.vector_store import QdrantVectorStore

            _store_cache = QdrantVectorStore()
    return _store_cache


def reset_vector_store() -> None:
    global _store_cache
    _store_cache = None
