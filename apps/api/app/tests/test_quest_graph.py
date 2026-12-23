"""Phase 3 tests — LangGraph QuestGenState cyclic graph (spec §7)."""
from __future__ import annotations

import pytest

from app.agents.quest_graph import QuestContext, build_quest_graph
from app.rag.embeddings import HashingEmbedder
from app.rag.llm_client import NullLLM
from app.rag.vector_store import ChunkPayload, InMemoryVectorStore
from app.tests.fake_llm import ScriptedLLM

PARALLEL_TEXT = (
    "In a parallel circuit the potential difference across each resistor is "
    "the same while current splits. The equivalent resistance obeys "
    "1/Rp = 1/R1 + 1/R2. Two 6 ohm resistors in parallel give 3 ohm total."
)
OHMS_TEXT = (
    "Ohm's law states V = I R at constant temperature. Resistance measures "
    "how strongly a conductor opposes current flow, measured in ohm."
)


def _card(native_ok: bool = True, with_sympy: bool = True) -> dict:
    canonical = (
        "Two 6 ohm resistors are connected in parallel. What is the "
        "equivalent resistance?"
    )
    native = canonical if native_ok else canonical.replace("6 ohm", "30 ohm")
    challenge = {
        "type": "MCQ",
        "prompt": canonical,
        "canonical_en": canonical,
        "prompt_native": native,
        "options": [
            {"id": "A", "label": "12 Ω", "misconception_tag": "SERIES_CONFUSION",
             "feedback": "Adding directly is for series!"},
            {"id": "B", "label": "3 Ω", "misconception_tag": None,
             "feedback": "Correct! 1/6+1/6=1/3, flip it."},
            {"id": "C", "label": "1/3 Ω", "misconception_tag": "FORGOT_RECIPROCAL",
             "feedback": "Don't forget to flip!"},
            {"id": "D", "label": "6 Ω", "misconception_tag": "IGNORED_BRANCH",
             "feedback": "A second path lowers resistance."},
        ],
        "correct_option_id": "B",
        "hints": ["Use 1/Rp = 1/R1 + 1/R2"],
    }
    if with_sympy:
        challenge["sympy_script"] = (
            "from sympy import Rational\n"
            "expected_answer = 1/(Rational(1,6)+Rational(1,6))"
        )
    return {
        "title": "Resistors in Parallel — Split Paths",
        "code_mix_ratio": {"native_pct": 70, "english_pct": 30, "lang": "ta"},
        "content_blocks": [
            {
                "block_id": "b1",
                "text": PARALLEL_TEXT,
                "text_en": PARALLEL_TEXT,
                "source_chunk_ids": ["c0"],
            }
        ],
        "challenge": challenge,
        "expected_time_ms": 35000,
        "xp_reward": 50,
    }


def _rewrite() -> dict:
    return {
        "native_query": "parallel resistance 6 ohm",
        "canonical_en_query": "equivalent resistance of two 6 ohm resistors in parallel",
        "extracted_symbols": ["1/Rp", "6 ohm"],
    }


def _labels() -> dict:
    return {"labels": [{"block_id": "b1", "label": "SUPPORTED"}]}


async def _seeded_store() -> InMemoryVectorStore:
    store = InMemoryVectorStore()
    embedder = HashingEmbedder()
    embs = await embedder.embed_documents([PARALLEL_TEXT, OHMS_TEXT])
    for i, (text, emb) in enumerate(zip([PARALLEL_TEXT, OHMS_TEXT], embs)):
        await store.upsert(
            [
                (
                    f"c{i}",
                    emb,
                    ChunkPayload(
                        doc_id="doc-1",
                        parent_id=f"p{i}",
                        page_number=2 if i == 0 else 1,
                        bbox=[0.1, 0.2, 0.9, 0.45],
                        text=text,
                        section_path="12. Electricity > 12.6 Parallel",
                    ),
                )
            ]
        )
    return store


def _ctx(llm, store, repo=None) -> QuestContext:
    return QuestContext(
        repo=repo or _FakeRepo(),
        embedder=HashingEmbedder(),
        store=store,
        llm=llm,
        voice=None,
    )


class _FakeRepo:
    """Minimal repo surface used by the graph (edges + quest persistence)."""

    def __init__(self):
        from app.repositories.memory import InMemoryRepository

        self._repo = InMemoryRepository()
        self.saved_quests = []

    async def list_edges(self, campaign_id):
        return await self._repo.list_edges(campaign_id)

    async def save_quest(self, record):
        self.saved_quests.append(record)
        return await self._repo.save_quest(record)


async def _run(llm, store=None, query="explain equivalent resistance of parallel resistors 6 ohm"):
    store = store or await _seeded_store()
    graph = build_quest_graph(_ctx(llm, store))
    initial = {
        "user_id": "u1",
        "campaign_id": "camp1",
        "node_id": "n1",
        "goal_text": "Master Class 12 Electricity",
        "user_query": query,
        "learner_profile": {"lang": "ta", "code_mix_native_pct": 70},
        "retry_count": 0,
        "trace_events": [],
        "status": "OK",
    }
    final = None
    async for update in graph.astream(initial, stream_mode="updates"):
        for _name, state in update.items():
            if isinstance(state, dict):
                final = {**(final or {}), **state}
    return final


class TestHappyPath:
    async def test_full_pipeline_ok(self):
        llm = ScriptedLLM([_rewrite(), _card(), _labels()])
        final = await _run(llm)
        assert final["status"] == "OK"
        quest = final["final_quest"]
        assert quest is not None
        assert quest["challenge"]["correct_option_id"] == "B"
        assert final["sympy_result"]["passed"] is True
        assert final["grounding_result"]["passed"] is True
        assert final["parity_result"]["passed"] is True
        assert final["crag_verdict"] in ("CORRECT", "AMBIGUOUS")

    async def test_trace_event_order(self):
        llm = ScriptedLLM([_rewrite(), _card(), _labels()])
        final = await _run(llm)
        steps = [e["step"] for e in final["trace_events"]]
        expected = [
            "rewriting", "retrieving", "reranking", "crag_gate",
            "synthesizing", "verifying_grounding", "verifying_sympy",
            "verifying_parity", "ready",
        ]
        # web_search/merge may interleave when CRAG is AMBIGUOUS
        filtered = [s for s in steps if s in expected]
        assert filtered == expected

    async def test_sympy_gate_runs_real_sandbox(self):
        llm = ScriptedLLM([_rewrite(), _card(), _labels()])
        final = await _run(llm)
        assert final["sympy_result"]["executed"] is True
        assert final["sympy_result"]["computed_value"] == pytest.approx(3.0)


class TestRetryLoop:
    async def test_parity_failure_retries_then_passes(self):
        # card 1 has 3→30Ω drift; card 2 is clean
        llm = ScriptedLLM([_rewrite(), _card(native_ok=False), _labels(),
                           _card(native_ok=True), _labels()])
        final = await _run(llm)
        assert final["status"] == "OK"
        assert final["retry_count"] == 1
        steps = [e["step"] for e in final["trace_events"]]
        assert "retry" in steps
        assert final["parity_result"]["passed"] is True

    async def test_exhausted_retries_fall_back_to_extractive_card(self):
        # numerical cards missing sympy_script fail the gate 3x → fallback
        llm = ScriptedLLM([
            _rewrite(),
            _card(with_sympy=False),
            _card(with_sympy=False),
            _card(with_sympy=False),
        ])
        final = await _run(llm)
        assert final["status"] == "FALLBACK_SAFE"
        card = final["final_quest"]
        assert card["fallback"] is True
        assert card.get("challenge") is None
        assert "verification" in card["warning"].lower() or "did not pass" in card["warning"]
        assert card["content_blocks"][0]["source_chunk_ids"] == ["c0"]


class TestFailureModes:
    async def test_out_of_corpus_insufficient_sources(self):
        store = InMemoryVectorStore()  # empty index
        final = await _run(NullLLM(), store=store,
                           query="quantum chromodynamics lattice gauge coupling")
        assert final["status"] == "INSUFFICIENT_SOURCES"
        steps = [e["step"] for e in final["trace_events"]]
        assert "insufficient" in steps

    async def test_no_llm_refuses_to_fabricate(self):
        final = await _run(NullLLM())
        # generation fails honestly, then degrades to the extractive
        # fallback card (challenge=None) — never a fabricated question
        assert final["status"] == "FALLBACK_SAFE"
        assert final["final_quest"]["fallback"] is True
        assert final["final_quest"]["challenge"] is None
        # the honest ERROR detail from the failed generation is preserved
        assert "refusing to fabricate" in final.get("error_detail", "")
