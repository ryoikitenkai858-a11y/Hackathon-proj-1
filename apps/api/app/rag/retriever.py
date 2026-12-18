"""Hybrid retrieval: Dense + Sparse + Graph with Reciprocal Rank Fusion —
spec §5 Stage C.

Three retrievers run IN PARALLEL (asyncio.gather), fused with RRF
(w_dense=1.0, w_sparse=0.85, w_graph=0.65, k=60), then reranked.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.rag.embeddings import Embedder
from app.rag.query_processor import ProcessedQuery
from app.rag.vector_store import ScoredPoint, VectorStore

logger = logging.getLogger(__name__)

DEFAULT_WEIGHTS: dict[str, float] = {
    "dense": 1.0,
    "sparse": 0.85,
    "graph": 0.65,
}
DEFAULT_K = 60
DENSE_TOP_K = 20
SPARSE_TOP_K = 20
GRAPH_TOP_K = 10
FUSED_TOP_K = 25


def rrf_fuse(
    ranked_lists: dict[str, list[str]],
    weights: dict[str, float] | None = None,
    k: int = DEFAULT_K,
) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion over named ranked lists.

    score(d) = sum over retrievers r of w_r / (k + rank_r(d))
    Returns candidates sorted by descending score (best first).
    """
    weights = weights or DEFAULT_WEIGHTS
    scores: dict[str, float] = defaultdict(float)

    for retriever, doc_ids in ranked_lists.items():
        weight = weights.get(retriever, 0.0)
        if weight == 0.0:
            continue
        seen: set[str] = set()
        for rank, doc_id in enumerate(doc_ids, start=1):
            if doc_id in seen:
                continue  # dedupe within a single list
            seen.add(doc_id)
            scores[doc_id] += weight / (k + rank)

    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


@dataclass
class RetrievalTelemetry:
    top_score: float = 0.0
    mean_score: float = 0.0
    latency_ms: float = 0.0
    source_mix: dict[str, int] = field(default_factory=dict)


@dataclass
class FusedCandidate:
    point_id: str
    rrf_score: float
    payload: dict[str, Any]


class HybridRetriever:
    """Parallel Dense + Sparse + Graph retrieval with RRF fusion (Stage C)."""

    def __init__(self, store: VectorStore, embedder: Embedder):
        self._store = store
        self._embedder = embedder

    async def retrieve(
        self, query: ProcessedQuery, *, top_k: int = FUSED_TOP_K
    ) -> tuple[list[FusedCandidate], RetrievalTelemetry]:
        started = time.perf_counter()

        # canonical dense query; native query dense when different (best-of)
        canonical_emb = await self._embedder.embed_query(
            f"{query.canonical_en_query} {' '.join(query.extracted_symbols)}"
        )
        native_needed = query.native_query.strip() != query.canonical_en_query.strip()
        native_emb = (
            await self._embedder.embed_query(query.native_query)
            if native_needed
            else None
        )
        hyde_emb = (
            await self._embedder.embed_query(query.hyde_snippet)
            if query.hyde_snippet
            else None
        )

        scope = query.concept_scope or None

        async def dense_search(emb) -> list[ScoredPoint]:
            return await self._store.search_dense(emb.dense, top_k=DENSE_TOP_K,
                                                  concept_ids=None)

        dense_tasks = [dense_search(canonical_emb)]
        if native_emb:
            dense_tasks.append(dense_search(native_emb))
        if hyde_emb:
            dense_tasks.append(dense_search(hyde_emb))

        sparse_query_text = " ".join(
            [query.canonical_en_query, *query.extracted_symbols]
        ).strip()
        sparse_emb = await self._embedder.embed_query(sparse_query_text)

        async def sparse_search() -> list[ScoredPoint]:
            return await self._store.search_sparse(
                sparse_emb.sparse, top_k=SPARSE_TOP_K, concept_ids=None
            )

        async def graph_search() -> list[ScoredPoint]:
            """1-hop expansion: chunks anchored to active concept + prereqs."""
            if not scope:
                return []
            return await self._store.search_dense(
                canonical_emb.dense, top_k=GRAPH_TOP_K, concept_ids=scope
            )

        results = await asyncio.gather(
            *dense_tasks, sparse_search(), graph_search()
        )

        dense_lists = results[: len(dense_tasks)]
        sparse_list = results[len(dense_tasks)]
        graph_list = results[len(dense_tasks) + 1]

        ranked_lists: dict[str, list[str]] = {
            "dense": _best_of_dense(dense_lists),
            "sparse": [p.id for p in sparse_list],
            "graph": [p.id for p in graph_list],
        }
        fused = rrf_fuse(ranked_lists, k=DEFAULT_K)

        by_id: dict[str, ScoredPoint] = {}
        for lst in (*dense_lists, sparse_list, graph_list):
            for p in lst:
                # keep highest-scored payload if seen twice
                if p.id not in by_id or p.score > by_id[p.id].score:
                    by_id[p.id] = p

        candidates = [
            FusedCandidate(point_id=pid, rrf_score=score,
                           payload=(by_id.get(pid).payload if pid in by_id else {}))
            for pid, score in fused[:top_k]
        ]

        rrf_scores = [c.rrf_score for c in candidates]
        source_mix = {
            "dense": len(ranked_lists["dense"]),
            "sparse": len(ranked_lists["sparse"]),
            "graph": len(ranked_lists["graph"]),
        }
        telemetry = RetrievalTelemetry(
            top_score=max(rrf_scores, default=0.0),
            mean_score=(sum(rrf_scores) / len(rrf_scores)) if rrf_scores else 0.0,
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            source_mix=source_mix,
        )
        return candidates, telemetry


def _best_of_dense(dense_lists: list[list[ScoredPoint]]) -> list[str]:
    """Merge parallel dense result lists preserving best rank per point."""
    order: list[str] = []
    seen: set[str] = set()
    for lst in dense_lists:
        for p in lst:
            if p.id not in seen:
                seen.add(p.id)
                order.append(p.id)
    return order
