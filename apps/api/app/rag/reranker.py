"""Multilingual cross-encoder reranking + parent hydration (spec §5 Stage C).

Providers:
  * `local_bgem3` — BAAI/bge-reranker-v2-m3 (local/TEI), lazy import
  * `cohere`      — Cohere rerank v3.5 via HTTP
  * `lexical`     — deterministic token-overlap scorer (graceful fallback,
                    logged clearly when no reranker model is installed)

Keeps top-5 child chunks with normalized scores in [0, 1] + telemetry.
"""
from __future__ import annotations

import logging
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

import httpx

from app.config import settings
from app.rag.embeddings import tokenize
from app.rag.retriever import FusedCandidate, RetrievalTelemetry

logger = logging.getLogger(__name__)

RERANK_TOP_K = 5


@dataclass
class RerankedChunk:
    child_id: str
    parent_id: str
    score: float
    page_number: int
    bbox: list[float]
    text: str
    parent_text: str = ""
    section_path: str = ""
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class RerankResult:
    chunks: list[RerankedChunk]
    top_score: float
    mean_score: float
    latency_ms: float
    provider: str


@runtime_checkable
class Reranker(Protocol):
    name: str

    async def score(self, query: str, texts: list[str]) -> list[float]: ...


class LexicalReranker:
    """Deterministic overlap scorer — honest fallback, clearly named."""

    name = "lexical"

    async def score(self, query: str, texts: list[str]) -> list[float]:
        q = set(tokenize(query))
        if not q:
            return [0.0] * len(texts)
        scores = []
        for text in texts:
            t = tokenize(text)
            if not t:
                scores.append(0.0)
                continue
            overlap = len(q & set(t))
            # sublinear coverage + tiny length normalization
            scores.append(min(1.0, math.log1p(overlap) / math.log1p(len(q))))
        return scores


class CohereReranker:
    name = "cohere"

    def __init__(self, api_key: str, model: str = "rerank-v3.5"):
        self._api_key = api_key
        self._model = model

    async def score(self, query: str, texts: list[str]) -> list[float]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.cohere.com/v2/rerank",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"model": self._model, "query": query, "documents": texts},
            )
            resp.raise_for_status()
            data = resp.json()
        by_index = {
            r["index"]: float(r["relevance_score"]) for r in data.get("results", [])
        }
        return [by_index.get(i, 0.0) for i in range(len(texts))]


class BgeRerankerLocal:
    """BAAI/bge-reranker-v2-m3 cross-encoder (lazy import)."""

    name = "local_bgem3"

    def __init__(self, model_name: str = "BAAI/bge-reranker-v2-m3"):
        try:
            from FlagEmbedding import FlagReranker  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "RERANKER_PROVIDER=local_bgem3 requires `pip install FlagEmbedding`"
            ) from exc
        self._model = FlagReranker(model_name, use_fp16=False)

    async def score(self, query: str, texts: list[str]) -> list[float]:
        pairs = [[query, t] for t in texts]
        raw = self._model.compute_score(pairs, normalize=True)
        if isinstance(raw, float):
            raw = [raw]
        return [float(min(max(s, 0.0), 1.0)) for s in raw]


def get_reranker() -> Reranker:
    provider = settings.reranker_provider
    if provider == "local_bgem3":
        try:
            return BgeRerankerLocal()
        except RuntimeError as exc:
            logger.warning("%s — falling back to lexical reranker", exc)
            return LexicalReranker()
    if provider == "cohere" and settings.cohere_api_key:
        return CohereReranker(settings.cohere_api_key)
    if provider == "cohere":
        logger.warning("COHERE_API_KEY unset — falling back to lexical reranker")
    if provider not in ("lexical", "llm_fast"):
        logger.warning(
            "RERANKER_PROVIDER=%s unavailable — using deterministic lexical reranker",
            provider,
        )
    return LexicalReranker()


async def rerank_and_hydrate(
    query: str,
    candidates: list[FusedCandidate],
    *,
    reranker: Reranker | None = None,
    parent_lookup: dict[str, dict[str, Any]] | None = None,
    top_k: int = RERANK_TOP_K,
) -> RerankResult:
    """Score fused children, keep top-k, hydrate parent text for context.

    `parent_lookup`: parent_id -> parent record (from Postgres in live mode;
    tests pass an in-memory dict).
    """
    reranker = reranker or get_reranker()
    started = time.perf_counter()
    texts = [c.payload.get("text", "") for c in candidates]
    scores = await reranker.score(query, texts)

    ranked = sorted(
        zip(candidates, scores), key=lambda pair: (-pair[1], pair[0].point_id)
    )[:top_k]

    chunks: list[RerankedChunk] = []
    for cand, score in ranked:
        parent_id = str(cand.payload.get("parent_id", ""))
        parent_rec = (parent_lookup or {}).get(parent_id, {})
        chunks.append(
            RerankedChunk(
                child_id=cand.point_id,
                parent_id=parent_id,
                score=round(float(min(max(score, 0.0), 1.0)), 4),
                page_number=int(cand.payload.get("page_number", 0)),
                bbox=list(cand.payload.get("bbox", [])),
                text=str(cand.payload.get("text", "")),
                parent_text=str(parent_rec.get("raw_text", "")),
                section_path=str(cand.payload.get("section_path", "")),
                payload=dict(cand.payload),
            )
        )

    scored = [c.score for c in chunks]
    return RerankResult(
        chunks=chunks,
        top_score=max(scored, default=0.0),
        mean_score=(sum(scored) / len(scored)) if scored else 0.0,
        latency_ms=round((time.perf_counter() - started) * 1000, 2),
        provider=reranker.name,
    )
