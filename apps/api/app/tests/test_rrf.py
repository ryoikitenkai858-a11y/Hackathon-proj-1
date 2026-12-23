"""Unit tests for Reciprocal Rank Fusion (spec §5 Stage C)."""
from __future__ import annotations

from app.rag.retriever import DEFAULT_K, DEFAULT_WEIGHTS, rrf_fuse


class TestRRF:
    def test_single_retriever_orders_by_rank(self):
        result = rrf_fuse({"dense": ["a", "b", "c"]})
        ids = [doc_id for doc_id, _ in result]
        assert ids == ["a", "b", "c"]

    def test_fusion_math_exact(self):
        ranked = {"dense": ["a", "b"], "sparse": ["b", "a"]}
        result = dict(rrf_fuse(ranked, k=60))
        expected_a = 1.0 / 61 + 0.85 / 62
        expected_b = 1.0 / 62 + 0.85 / 61
        assert abs(result["a"] - expected_a) < 1e-12
        assert abs(result["b"] - expected_b) < 1e-12
        # 'a' wins: rank-1 in the heavier dense list beats rank-1 sparse
        assert result["a"] > result["b"]

    def test_doc_in_multiple_lists_accumulates(self):
        result = dict(rrf_fuse({"dense": ["a"], "sparse": ["a"], "graph": ["a"]}))
        assert result["a"] == 1.0 / 61 + 0.85 / 61 + 0.65 / 61

    def test_rrf_beats_recency_intuition(self):
        """A doc ranked 2nd everywhere can beat a doc ranked 1st in one list."""
        ranked = {
            "dense": ["x", "consensus"],
            "sparse": ["y", "consensus"],
            "graph": ["z", "consensus"],
        }
        result = dict(rrf_fuse(ranked))
        assert result["consensus"] > result["x"]

    def test_duplicate_ids_within_list_counted_once(self):
        result = rrf_fuse({"dense": ["a", "a", "a"]})
        assert len(result) == 1

    def test_unknown_retriever_weight_zero(self):
        result = rrf_fuse({"dense": ["a"], "mystery": ["b"]})
        ids = [doc_id for doc_id, _ in result]
        assert ids == ["a"]

    def test_empty_inputs(self):
        assert rrf_fuse({}) == []

    def test_defaults(self):
        assert DEFAULT_K == 60
        assert DEFAULT_WEIGHTS == {"dense": 1.0, "sparse": 0.85, "graph": 0.65}
