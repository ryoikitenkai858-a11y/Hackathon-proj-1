"""Phase 5 tests — +5 Days FSRS sim, offline-pack, telemetry sync-batch,
metrics JSON, and seed-PDF serving."""
from __future__ import annotations

import json
import sys

import pytest
from fastapi.testclient import TestClient

from app.deps import get_embedder, get_llm, get_repository, get_vector_store
from app.rag.embeddings import HashingEmbedder
from app.rag.llm_client import NullLLM
from app.rag.vector_store import InMemoryVectorStore
from app.repositories.memory import InMemoryRepository
from app.tests.fake_llm import ScriptedLLM

PARALLEL_TEXT = (
    "In a parallel circuit the potential difference across each resistor is "
    "the same while current splits. 1/Rp = 1/R1 + 1/R2. Two 6 ohm resistors "
    "in parallel give 3 ohm equivalent resistance."
)


def _card() -> dict:
    canonical = (
        "Two 6 ohm resistors are connected in parallel. What is the "
        "equivalent resistance?"
    )
    return {
        "title": "Resistors in Parallel",
        "content_blocks": [
            {"block_id": "b1", "text": PARALLEL_TEXT, "text_en": PARALLEL_TEXT,
             "source_chunk_ids": ["c0"]}
        ],
        "challenge": {
            "type": "MCQ",
            "prompt": canonical,
            "canonical_en": canonical,
            "prompt_native": canonical,
            "options": [
                {"id": "A", "label": "12 Ω", "misconception_tag": "SERIES_CONFUSION",
                 "feedback": "Adding is for series!"},
                {"id": "B", "label": "3 Ω", "misconception_tag": None,
                 "feedback": "Correct!"},
                {"id": "C", "label": "1/3 Ω", "misconception_tag": "FORGOT_RECIPROCAL",
                 "feedback": "Don't forget the flip!"},
                {"id": "D", "label": "6 Ω", "misconception_tag": "IGNORED_BRANCH",
                 "feedback": "A second path lowers resistance."},
            ],
            "correct_option_id": "B",
            "hints": ["Use 1/Rp = 1/R1 + 1/R2"],
            "sympy_script": (
                "from sympy import Rational\n"
                "expected_answer = 1/(Rational(1,6)+Rational(1,6))"
            ),
        },
        "expected_time_ms": 35000,
        "xp_reward": 50,
    }


def _rewrite() -> dict:
    return {
        "native_query": "parallel resistance 6 ohm",
        "canonical_en_query": "equivalent resistance of parallel 6 ohm resistors",
        "extracted_symbols": ["1/Rp"],
    }


@pytest.fixture()
def api(monkeypatch):
    monkeypatch.setitem(sys.modules, "edge_tts", None)
    from app.config import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "")

    repo = InMemoryRepository()
    store = InMemoryVectorStore()
    llm_holder = {"llm": NullLLM()}

    async def _seed():
        emb = HashingEmbedder()
        embs = await emb.embed_documents([PARALLEL_TEXT])
        from app.rag.vector_store import ChunkPayload

        await store.upsert([
            ("c0", embs[0],
             ChunkPayload(doc_id="d1", parent_id="p0", page_number=2,
                          bbox=[0.1, 0.2, 0.9, 0.45], text=PARALLEL_TEXT,
                          section_path="12.6 Parallel"))
        ])

    import asyncio

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(_seed())
    finally:
        loop.close()

    from app.main import app

    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_embedder] = lambda: HashingEmbedder()
    app.dependency_overrides[get_vector_store] = lambda: store
    app.dependency_overrides[get_llm] = lambda: llm_holder["llm"]

    with TestClient(app) as client:
        yield client, repo, llm_holder, store
    app.dependency_overrides.clear()


def _create(client) -> tuple[str, str, str]:
    created = client.post(
        "/api/v1/campaigns",
        json={"goal_text": "Master parallel resistance concepts"},
    ).json()
    cid = created["campaign"]["id"]
    core = next(n for n in created["nodes"] if n["node_type"] == "CORE")
    boss = next(n for n in created["nodes"] if n["node_type"] == "BOSS")
    return cid, core["id"], boss["id"]


def _seeded_quest(client, core_id: str, llm_holder) -> str:
    llm_holder["llm"] = ScriptedLLM([
        _rewrite(), _card(),
        {"labels": [{"block_id": "b1", "label": "SUPPORTED"}]},
    ])
    raw = ""
    with client.stream(
        "POST",
        f"/api/v1/nodes/{core_id}/quest/stream",
        json={"user_query": "explain equivalent resistance parallel 6 ohm"},
    ) as resp:
        for chunk in resp.iter_text():
            raw += chunk
    for block in raw.strip().split("\n\n"):
        if block.startswith("event: quest_ready"):
            data = json.loads(
                next(l[6:] for l in block.splitlines() if l.startswith("data: "))
            )
            return data["quest"]["quest_id"]
    raise AssertionError(f"no quest_ready in stream: {raw[-400:]}")


class TestFastForwardDays:
    def test_decay_lowers_shield_hp(self, api):
        client, repo, llm, _ = api
        _, core_id, _ = _create(client)
        quest_id = _seeded_quest(client, core_id, llm)

        # build review history: two correct answers (FSRS reviews happen)
        for _ in range(2):
            r = client.post(
                f"/api/v1/quests/{quest_id}/submit",
                json={
                    "is_correct": True,
                    "selected_option_id": "B",
                    "response_time_ms": 9000,
                    "expected_time_ms": 35000,
                    "hint_level_used": 0,
                    "translate_tap_count": 0,
                },
            )
            assert r.status_code == 200

        resp = client.post(
            "/api/v1/demo/fast-forward-days", json={"days": 30}
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["days"] == 30
        assert len(body["updated"]) >= 1
        entry = body["updated"][0]
        assert entry["hp_after"] <= entry["hp_before"]
        assert entry["hp_after"] < 100  # 30 days of decay must bite
        assert entry["due_at"] is not None

    def test_no_reviews_noop(self, api):
        client, _, _, _ = api
        _, _, _ = _create(client)
        resp = client.post(
            "/api/v1/demo/fast-forward-days", json={"days": 5}
        )
        assert resp.status_code == 200
        assert resp.json()["updated"] == []


class TestOfflinePack:
    def test_pack_contains_graph_and_quests(self, api):
        client, repo, llm, _ = api
        cid, core_id, _ = _create(client)
        quest_id = _seeded_quest(client, core_id, llm)

        resp = client.get(f"/api/v1/campaigns/{cid}/offline-pack")
        assert resp.status_code == 200
        pack = resp.json()
        assert pack["campaign"]["id"] == cid
        assert len(pack["nodes"]) == 2
        assert len(pack["edges"]) == 1
        assert any(q["id"] == quest_id for q in pack["quests"])
        quest = next(q for q in pack["quests"] if q["id"] == quest_id)
        assert quest["payload"]["challenge"]["correct_option_id"] == "B"
        assert pack["generated_at"]


class TestTelemetrySyncBatch:
    def test_replay_offline_events(self, api):
        client, repo, llm, _ = api
        cid, core_id, _ = _create(client)
        quest_id = _seeded_quest(client, core_id, llm)

        events = [
            {
                "quest_id": quest_id,
                "body": {
                    "is_correct": False,
                    "selected_option_id": "A",
                    "misconception_tag": "SERIES_CONFUSION",
                    "response_time_ms": 18000,
                    "expected_time_ms": 35000,
                    "dwell_time_ms": 20000,
                    "translate_tap_count": 0,
                },
            },
            {
                "quest_id": quest_id,
                "body": {
                    "is_correct": False,
                    "selected_option_id": "C",
                    "misconception_tag": "FORGOT_RECIPROCAL",
                    "response_time_ms": 40000,
                    "expected_time_ms": 35000,
                    "dwell_time_ms": 35000,
                    "translate_tap_count": 3,
                    "translated_terms": ["equivalent resistance"],
                },
            },
        ]
        resp = client.post("/api/v1/telemetry/sync-batch", json={"events": events})
        assert resp.status_code == 200
        body = resp.json()
        assert body["synced"] == 2
        assert body["failed"] == 0

        # same acceptance side-effects as a live double-wrong submit
        graph = client.get(f"/api/v1/campaigns/{cid}/graph").json()
        assert any(n["node_type"] == "SIDE_QUEST" for n in graph["nodes"])
        core = next(n for n in graph["nodes"] if n["node_type"] == "CORE")
        assert core["learner"]["current_code_mix_pct"] == 85
        assert core["learner"]["current_modality"] == "VOICE_ANALOGY"

    def test_unknown_quest_reports_failure_not_500(self, api):
        client, _, _, _ = api
        resp = client.post(
            "/api/v1/telemetry/sync-batch",
            json={
                "events": [
                    {
                        "quest_id": "00000000-0000-0000-0000-000000000000",
                        "body": {"is_correct": True},
                    }
                ]
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["synced"] == 0
        assert body["failed"] == 1


class TestMetricsEndpoint:
    def test_empty_then_serves_json(self, api, monkeypatch, tmp_path):
        from app.config import settings

        client, _, _, _ = api
        monkeypatch.setattr(settings, "evals_results_dir", tmp_path)

        empty = client.get("/api/v1/metrics").json()
        assert empty["available"] == []

        payload = {"summary": {"faithfulness": 0.9}}
        (tmp_path / "ragas_eval.json").write_text(json.dumps(payload))
        full = client.get("/api/v1/metrics").json()
        assert "ragas" in full["available"]
        assert full["ragas"]["summary"]["faithfulness"] == 0.9


class TestDocPdf:
    def test_serves_demo_pdf(self, api):
        client, _, _, _ = api
        resp = client.get("/api/v1/docs/demo-ncert-ch12/pdf")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/pdf"
        assert resp.content[:5] == b"%PDF-"

    def test_unknown_doc_404(self, api):
        client, _, _, _ = api
        assert client.get("/api/v1/docs/nope/pdf").status_code == 404

    def test_traversal_rejected(self, api):
        client, _, _, _ = api
        assert client.get("/api/v1/docs/..%2Fsecret/pdf").status_code in (400, 404)
