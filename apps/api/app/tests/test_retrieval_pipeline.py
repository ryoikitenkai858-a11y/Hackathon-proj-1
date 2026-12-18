"""Stage C acceptance test — Tamil/Tanglish query retrieves the exact English
NCERT page with page_number + bbox + top-5 reranked scores (spec §14 Phase 2).
"""
from __future__ import annotations

import pytest

from app.rag.crag import crag_gate, grade_retrieval
from app.rag.ingestion import ingest_pdf
from app.rag.query_processor import process_query
from app.rag.reranker import LexicalReranker, rerank_and_hydrate
from app.rag.retriever import HybridRetriever


@pytest.fixture
async def ingested(electricity_pdf, in_memory_store, hash_embedder):
    result = await ingest_pdf(
        electricity_pdf,
        embedder=hash_embedder,
        store=in_memory_store,
        title="NCERT Class 10 Science",
        subject="Science",
        chapter="Ch. 12 Electricity",
    )
    return result, in_memory_store, hash_embedder


class TestAcceptanceTanglishRetrieval:
    async def test_tanglish_query_hits_parallel_page(self, ingested):
        result, store, embedder = ingested
        retriever = HybridRetriever(store, embedder)

        query = await process_query(
            "parallel resistance enna aagum 6 ohm 6 ohm", llm=None
        )
        assert query.lang == "code_mix_ta_en"  # Tanglish detected

        candidates, telemetry = await retriever.retrieve(query)
        assert candidates, "retrieval must return candidates"
        assert telemetry.latency_ms > 0
        assert telemetry.source_mix["dense"] > 0
        assert telemetry.source_mix["sparse"] > 0

        parent_lookup = {
            p.chunk_id: {"raw_text": p.raw_text} for p in result.parents
        }
        reranked = await rerank_and_hydrate(
            query.canonical_en_query,
            candidates,
            reranker=LexicalReranker(),
            parent_lookup=parent_lookup,
            top_k=5,
        )

        # top-5 with normalized scores
        assert 1 <= len(reranked.chunks) <= 5
        assert 0.0 <= reranked.top_score <= 1.0
        assert reranked.mean_score <= reranked.top_score

        best = reranked.chunks[0]
        # THE acceptance: exact page + bbox from the English NCERT-style page
        assert best.page_number == 2, "parallel section lives on page 2"
        assert len(best.bbox) == 4
        assert all(0.0 <= v <= 1.0 for v in best.bbox)
        assert "parallel" in best.text.lower() or "parallel" in best.section_path.lower()
        assert best.parent_text, "parent chunk hydrated for context"
        assert best.section_path

    async def test_rrf_used_all_sources(self, ingested):
        _, store, embedder = ingested
        retriever = HybridRetriever(store, embedder)
        query = await process_query("ohm law V = IR", llm=None)
        _, telemetry = await retriever.retrieve(query)
        assert sum(telemetry.source_mix.values()) >= 2


class TestOutOfCorpus:
    async def test_unrelated_query_scores_low_then_insufficient(self, ingested, monkeypatch):
        _, store, embedder = ingested
        retriever = HybridRetriever(store, embedder)

        query = await process_query(
            "quantum chromodynamics lattice gauge theory coupling", llm=None
        )
        candidates, _ = await retriever.retrieve(query)
        reranked = await rerank_and_hydrate(
            query.canonical_en_query, candidates, reranker=LexicalReranker(), top_k=5
        )
        scores = [c.score for c in reranked.chunks]
        verdict = grade_retrieval(reranked.top_score, scores)
        assert verdict == "INCORRECT", (reranked.top_score, scores)

        # no Tavily key in the sandbox → INSUFFICIENT, never hallucinate
        monkeypatch.setattr("app.rag.crag.settings.tavily_api_key", "")
        gate = await crag_gate(
            top_score=reranked.top_score,
            scores=scores,
            query_text=query.canonical_en_query,
        )
        assert gate.verdict == "INSUFFICIENT_VERIFIED_SOURCES"
        assert gate.web_fallback is False
        assert gate.web_chunks == []


class TestCragVerdictsOnLocalRetrieval:
    async def test_good_query_is_correct_or_ambiguous(self, ingested, monkeypatch):
        _, store, embedder = ingested
        retriever = HybridRetriever(store, embedder)
        query = await process_query(
            "equivalent resistance of two 6 ohm resistors in parallel", llm=None
        )
        candidates, _ = await retriever.retrieve(query)
        reranked = await rerank_and_hydrate(
            query.canonical_en_query, candidates, reranker=LexicalReranker(), top_k=5
        )
        scores = [c.score for c in reranked.chunks]
        verdict = grade_retrieval(reranked.top_score, scores)
        assert verdict in ("CORRECT", "AMBIGUOUS"), (reranked.top_score, scores)

        monkeypatch.setattr("app.rag.crag.settings.tavily_api_key", "")
        gate = await crag_gate(
            top_score=reranked.top_score,
            scores=scores,
            query_text=query.canonical_en_query,
        )
        assert gate.verdict in ("CORRECT", "AMBIGUOUS")
        assert gate.use_local is True  # local textbook chunks are used
