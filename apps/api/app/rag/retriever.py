"""Hybrid retrieval: Dense + Sparse + Graph with Reciprocal Rank Fusion —
spec §5 Stage C.

Phase 1 ships the deterministic fusion math (unit-tested); the parallel
Qdrant/NetworkX retrievers land in Phase 2.
"""
from __future__ import annotations

from collections import defaultdict

DEFAULT_WEIGHTS: dict[str, float] = {
    "dense": 1.0,
    "sparse": 0.85,
    "graph": 0.65,
}
DEFAULT_K = 60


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
