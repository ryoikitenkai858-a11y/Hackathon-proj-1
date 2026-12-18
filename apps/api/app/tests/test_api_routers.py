"""Phase 3 API tests — campaigns, SSE quest stream, submit acceptance,
boss & voice routes (spec §10, §14 Phase 3 acceptance)."""
from __future__ import annotations

import json
import sys

import pytest
from fastapi.testclient import TestClient

from app.deps import get_embedder, get_llm, get_repository, get_vector_store
from app.rag.embeddings import HashingEmbedder
from app.rag.llm_client import NullLLM
from app.rag.vector_store import ChunkPayload, InMemoryVectorStore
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
                 "feedback": "Adding directly is for series circuits!"},
                {"id": "B", "label": "3 Ω", "misconception_tag": None,
                 "feedback": "Correct! 1/6 + 1/6 = 1/3, flip it."},
                {"id": "C", "label": "1/3 Ω", "misconception_tag": "FORGOT_RECIPROCAL",
                 "feedback": "Close — don't forget the flip!"},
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
    """TestClient with in-memory repo/store + scripted LLM."""
    monkeypatch.setitem(sys.modules, "edge_tts", None)  # no network in TTS
    from app.config import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "")

    repo = InMemoryRepository()
    store = InMemoryVectorStore()
    llm_holder = {"llm": NullLLM()}

    async def _seed():
        emb = HashingEmbedder()
        embs = await emb.embed_documents([PARALLEL_TEXT])
        await store.upsert([
            ("c0", embs[0],
             ChunkPayload(doc_id="d1", parent_id="p0", page_number=2,
                          bbox=[0.1, 0.2, 0.9, 0.45], text=PARALLEL_TEXT,
                          section_path="12.6 Parallel"))
        ])

    import asyncio

    # seed synchronously via a fresh loop (in-memory store, no IO)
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
        yield client, repo, llm_holder
    app.dependency_overrides.clear()


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw.strip().split("\n\n"):
        name, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        if name and data is not None:
            events.append((name, data))
    return events


class TestCampaignRoutes:
    def test_create_campaign_fallback_builder(self, api):
        client, repo, _ = api
        resp = client.post(
            "/api/v1/campaigns",
            json={"goal_text": "Master Class 12 Electricity chapter"},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["builder"] == "fallback_single_node"  # no LLM, no doc
        assert len(body["nodes"]) == 2  # CORE + BOSS
        assert len(body["edges"]) == 1

    def test_list_and_graph(self, api):
        client, repo, _ = api
        created = client.post(
            "/api/v1/campaigns", json={"goal_text": "Learn Ohm's law deeply"}
        ).json()
        cid = created["campaign"]["id"]

        listing = client.get("/api/v1/campaigns").json()
        assert any(c["id"] == cid for c in listing["campaigns"])

        graph = client.get(f"/api/v1/campaigns/{cid}/graph").json()
        assert len(graph["nodes"]) == 2
        core = next(n for n in graph["nodes"] if n["node_type"] == "CORE")
        assert core["learner"]["status"] == "UNLOCKED"
        boss = next(n for n in graph["nodes"] if n["node_type"] == "BOSS")
        assert boss["learner"]["status"] == "LOCKED"

    def test_adaptation_logs_endpoint(self, api):
        client, repo, _ = api
        created = client.post(
            "/api/v1/campaigns", json={"goal_text": "Learn series circuits now"}
        ).json()
        cid = created["campaign"]["id"]
        resp = client.get(f"/api/v1/campaigns/{cid}/adaptation-logs")
        assert resp.status_code == 200
        assert resp.json()["logs"] == []


class TestQuestStreamSSE:
    def test_stream_emits_traces_and_quest(self, api):
        client, repo, llm_holder = api
        # build the campaign with the default (fallback) LLM first, then
        # swap in the scripted LLM for the quest stream itself
        created = client.post(
            "/api/v1/campaigns", json={"goal_text": "Parallel circuits mastery"}
        ).json()
        core = next(n for n in created["nodes"] if n["node_type"] == "CORE")
        llm_holder["llm"] = ScriptedLLM([
            _rewrite(), _card(),
            {"labels": [{"block_id": "b1", "label": "SUPPORTED"}]},
        ])

        with client.stream(
            "POST",
            f"/api/v1/nodes/{core['id']}/quest/stream",
            json={"user_query": "explain equivalent resistance parallel 6 ohm"},
        ) as resp:
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith("text/event-stream")
            raw = "".join(chunk for chunk in resp.iter_text())

        events = _parse_sse(raw)
        names = [name for name, _ in events]
        assert "trace" in names
        assert names[-1] == "quest_ready"
        quest_event = next(d for n, d in events if n == "quest_ready")
        assert quest_event["quest"]["challenge"]["correct_option_id"] == "B"
        assert quest_event["sympy"]["passed"] is True

        trace_steps = [d["step"] for n, d in events if n == "trace"]
        assert "rewriting" in trace_steps
        assert "crag_gate" in trace_steps
        assert "synthesizing" in trace_steps
        assert "persisting" in trace_steps

    def test_stream_missing_node_404(self, api):
        client, _, _ = api
        resp = client.post(
            "/api/v1/nodes/00000000-0000-0000-0000-000000000000/quest/stream",
            json={"user_query": "x"},
        )
        assert resp.status_code == 404


class TestSubmitAcceptance:
    """spec §14 Phase 3 ACCEPTANCE: 2 wrong answers + 3 translate taps →
    SIDE_QUEST spawn + code-mix shift + VOICE_ANALOGY switch +
    adaptation_logs entry."""

    def _prepare(self, api):
        client, repo, _ = api
        created = client.post(
            "/api/v1/campaigns",
            json={"goal_text": "Master parallel resistance concepts"},
        ).json()
        core = next(n for n in created["nodes"] if n["node_type"] == "CORE")
        from app.repositories import QuestRecord
        import uuid

        quest = QuestRecord(
            id=str(uuid.uuid4()),
            user_id="",  # filled on submit via user resolution? quest needs owner
            node_id=core["id"],
            payload=_card(),
            crag_verdict="CORRECT",
            grounding_score=0.95,
            sympy_verified=True,
        )
        # attach to default user after creation
        import asyncio

        loop = asyncio.new_event_loop()
        try:
            user = loop.run_until_complete(
                repo.get_or_create_user("learner@vidhyaquest.dev")
            )
            quest.user_id = user.id
            loop.run_until_complete(repo.save_quest(quest))
        finally:
            loop.close()
        return client, repo, quest, core

    def test_two_wrongs_and_three_taps_mutate_skill_tree(self, api):
        client, repo, quest, core = self._prepare(api)

        # wrong #1 — classic series/parallel confusion, no taps
        r1 = client.post(
            f"/api/v1/quests/{quest.id}/submit",
            json={
                "is_correct": False,
                "selected_option_id": "A",
                "misconception_tag": "SERIES_CONFUSION",
                "response_time_ms": 18000,
                "expected_time_ms": 35000,
                "dwell_time_ms": 20000,
            },
        )
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["bkt_update"]["after"] < body1["bkt_update"]["before"]
        assert body1["fsrs_update"]["shield_state"] in (
            "MASTERED", "DECAYING", "CRITICAL_DECAY",
        )

        # wrong #2 + 3 translate taps (language friction!)
        r2 = client.post(
            f"/api/v1/quests/{quest.id}/submit",
            json={
                "is_correct": False,
                "selected_option_id": "C",
                "misconception_tag": "FORGOT_RECIPROCAL",
                "response_time_ms": 40000,
                "expected_time_ms": 35000,
                "dwell_time_ms": 35000,
                "translate_tap_count": 3,
                "translated_terms": ["equivalent resistance", "reciprocal"],
                "audio_replay_count": 2,
            },
        )
        assert r2.status_code == 200
        body2 = r2.json()

        # 1) SIDE_QUEST node spawned in the store (Postgres in live mode)
        spawns = [
            m for m in body2["mutated_nodes"]
            if m["type"] == "SPAWN_SIDE_QUEST"
        ]
        assert spawns, f"expected side-quest spawn, got {body2['mutated_nodes']}"
        sq = spawns[0]["node"]
        assert sq["node_type"] == "SIDE_QUEST"
        stored = asyncio_run(repo.get_node(sq["id"]))
        assert stored is not None and stored.node_type == "SIDE_QUEST"
        assert stored.spawned_by_log_id
        # remedial edge injected toward the blocked node
        assert any(
            e["edge_type"] == "REMEDIAL_INJECT"
            for e in [m.get("edge", {}) for m in body2["mutated_edges"]]
        ) or any(
            m["type"] == "REMEDIAL_INJECT" for m in body2["mutated_edges"]
        )

        # 2) code-mix shifted (70 + 20 capped at 85)
        state = asyncio_run(
            repo.get_learner_state(_default_user_id(repo), core["id"])
        )
        assert state.current_code_mix_pct == 85

        # 3) modality switched TEXT -> VOICE_ANALOGY
        assert state.current_modality == "VOICE_ANALOGY"

        # 4) adaptation_logs entry recorded with diagnoses
        logs = asyncio_run(repo.list_adaptation_logs(core["campaign_id"]))
        assert len(logs) >= 1
        tags = {d["tag"] for d in logs[-1].diagnosis_tags}
        assert "PREREQ_GAP" in tags
        assert "LEXICAL_FRICTION" in tags
        assert "MODALITY_MISMATCH" in tags
        # dampened slip: language friction raised effective slip
        assert logs[-1].slip_after is not None and logs[-1].slip_before is not None
        assert logs[-1].slip_after > logs[-1].slip_before

        # response contract
        assert "adaptation_log" in body2
        assert body2["adaptation_log"]["telemetry_summary"]

    def test_correct_submissions_unlock_downstream(self, api):
        client, repo, quest, core = self._prepare(api)
        bodies = []
        for _ in range(3):
            resp = client.post(
                f"/api/v1/quests/{quest.id}/submit",
                json={
                    "is_correct": True,
                    "selected_option_id": "B",
                    "response_time_ms": 9000,
                    "expected_time_ms": 35000,
                    "hint_level_used": 0,
                    "translate_tap_count": 0,
                },
            )
            assert resp.status_code == 200
            bodies.append(resp.json())
        body = bodies[-1]
        assert body["bkt_update"]["mastery_state"] == "MASTERED"
        assert body["xp_earned"] == 50
        # downstream (BOSS) node unlocked once mastery hits MASTERED
        assert any(b["unlocked_node_ids"] for b in bodies)

    def test_submit_unknown_quest_404(self, api):
        client, _, _ = api
        resp = client.post(
            "/api/v1/quests/00000000-0000-0000-0000-000000000000/submit",
            json={"is_correct": True},
        )
        assert resp.status_code == 404


def asyncio_run(coro):
    import asyncio

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _default_user_id(repo) -> str:
    return asyncio_run(repo.get_or_create_user("learner@vidhyaquest.dev")).id


class TestBossAndVoiceRoutes:
    def test_boss_start_and_turn(self, api):
        client, repo, _ = api
        created = client.post(
            "/api/v1/campaigns", json={"goal_text": "Parallel circuit mastery boss"}
        ).json()
        core = next(n for n in created["nodes"] if n["node_type"] == "CORE")

        start = client.post(f"/api/v1/nodes/{core['id']}/boss/start")
        assert start.status_code == 201
        body = start.json()
        assert body["boss_hp"] == 100
        assert len(body["checklist"]) == 4
        sid = body["session"]["id"]

        turn = client.post(
            f"/api/v1/boss/{sid}/turn", json={"transcript": "I think voltage stays same"}
        )
        assert turn.status_code == 200
        t = turn.json()
        assert t["status"] in ("IN_PROGRESS", "VICTORY", "RETRY")
        assert len(t["checklist_updates"]) == 4
        assert t["boss_hp_remaining"] <= 100
        assert t["npc_reply_text"]

    def test_voice_tts_endpoint(self, api):
        client, _, _ = api
        resp = client.post(
            "/api/v1/voice/tts", json={"text": "வணக்கம்", "lang": "ta"}
        )
        assert resp.status_code == 200
        body = resp.json()
        # no Sarvam key + no edge-tts in tests → honest browser fallback
        assert body["provider"] in ("browser", "cache", "edge_tts", "sarvam")
        if body["provider"] == "browser":
            assert body["fallback"] == "web_speech"

    def test_voice_stt_endpoint(self, api):
        client, _, _ = api
        resp = client.post(
            "/api/v1/voice/stt",
            files={"file": ("a.webm", b"\x00\x01binary", "audio/webm")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["text"] is None
        assert body["fallback"] == "web_speech"

    def test_audio_404(self, api):
        client, _, _ = api
        assert client.get("/api/v1/audio/nope.mp3").status_code == 404
