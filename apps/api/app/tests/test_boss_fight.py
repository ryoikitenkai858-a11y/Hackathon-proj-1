"""Phase 3 tests — Feynman Voice Boss Fight rubric engine (spec §6.5)."""
from __future__ import annotations

from app.adaptive.boss_fight import (
    BOSS_HP,
    build_checklist_from_texts,
    generate_checklist,
    play_turn,
    start_boss,
    victory_effects,
)
from app.repositories.memory import InMemoryRepository
from app.tests.fake_llm import ScriptedLLM

CONTEXT = (
    "In a parallel circuit the potential difference across each branch is "
    "identical. Current splits inversely with resistance through each path. "
    "Equivalent resistance follows 1/Rp = 1/R1 + 1/R2 and always falls below "
    "the smallest branch. Household appliances wire in parallel so each "
    "device works independently at full mains voltage."
)


class TestChecklist:
    def test_extractive_builds_four_items(self):
        items = build_checklist_from_texts([CONTEXT])
        assert len(items) == 4
        assert all(item["keywords"] for item in items)
        assert all(item["id"].startswith("item") for item in items)

    def test_pads_when_text_too_thin(self):
        items = build_checklist_from_texts(["short"])
        assert len(items) == 4  # padded with honest prompts

    async def test_llm_checklist_used_when_available(self):
        llm = ScriptedLLM([
            {"items": [
                {"id": "k1", "concept": "Voltage identical across branches",
                 "keywords": ["voltage", "identical", "branches"]},
                {"id": "k2", "concept": "Current splits with resistance",
                 "keywords": ["current", "splits", "resistance"]},
                {"id": "k3", "concept": "1/Rp = 1/R1 + 1/R2",
                 "keywords": ["reciprocal", "resistance", "sum"]},
                {"id": "k4", "concept": "Parallel household wiring",
                 "keywords": ["household", "parallel", "independent"]},
            ]}
        ])
        items = await generate_checklist([CONTEXT], llm=llm, node_title="Parallel")
        assert [i["id"] for i in items] == ["k1", "k2", "k3", "k4"]
        assert llm.calls == 1


class TestBossSession:
    async def test_start_session_full_hp(self):
        repo = InMemoryRepository()
        session = await start_boss(
            repo, user_id="u1", node_id="n1", context_texts=[CONTEXT]
        )
        assert session.boss_hp == BOSS_HP == 100
        assert session.status == "IN_PROGRESS"
        assert len(session.checklist) == 4
        assert await repo.get_boss_session(session.id) is not None

    async def test_full_coverage_victories_in_one_turn(self):
        repo = InMemoryRepository()
        session = await start_boss(
            repo, user_id="u1", node_id="n1", context_texts=[CONTEXT]
        )
        # transcript quotes every checklist sentence → all keywords present
        transcript = " ".join(i["sentence"] for i in session.checklist)
        result = await play_turn(repo, session, transcript)
        assert result.damage_dealt == 100  # 4 × 25
        assert result.boss_hp_remaining == 0
        assert result.status == "VICTORY"
        assert result.grader == "extractive_fallback"

    async def test_empty_answer_deals_no_damage(self):
        repo = InMemoryRepository()
        session = await start_boss(
            repo, user_id="u1", node_id="n1", context_texts=[CONTEXT]
        )
        result = await play_turn(repo, session, "ummmm... I don't know")
        assert result.damage_dealt == 0
        assert result.boss_hp_remaining == 100
        assert result.status == "IN_PROGRESS"  # round 1 of 3
        assert result.npc_reply_text  # Socratic follow-up provided

    async def test_retry_after_three_rounds(self):
        repo = InMemoryRepository()
        session = await start_boss(
            repo, user_id="u1", node_id="n1", context_texts=[CONTEXT]
        )
        for _ in range(3):
            result = await play_turn(repo, session, "no idea")
        assert result.status == "RETRY"
        assert result.boss_hp_remaining == 100

    async def test_llm_grades_and_misconception_costs_zero(self):
        repo = InMemoryRepository()
        session = await start_boss(
            repo, user_id="u1", node_id="n1", context_texts=[CONTEXT]
        )
        llm = ScriptedLLM([
            {
                "grades": [
                    {"item_id": "item1", "grade": "COVERED", "note": "yes"},
                    {"item_id": "item2", "grade": "PARTIAL", "note": "half"},
                    {"item_id": "item3", "grade": "MISCONCEPTION",
                     "note": "said series adds!"},
                    {"item_id": "item4", "grade": "MISSING", "note": ""},
                ],
                "npc_reply": "What happens to Rp when you add a second path?",
            }
        ])
        result = await play_turn(
            repo, session, "the voltage is same... current... adds up", llm=llm
        )
        assert result.grader == "llm"
        assert result.damage_dealt == 25 + 12 + 0 + 0
        assert result.boss_hp_remaining == 100 - 37
        grades = {g.item_id: g.grade for g in result.grades}
        assert grades["item3"] == "MISCONCEPTION"
        assert result.npc_reply_text.startswith("What happens")

    async def test_turn_after_victory_rejected(self):
        repo = InMemoryRepository()
        session = await start_boss(
            repo, user_id="u1", node_id="n1", context_texts=[CONTEXT]
        )
        transcript = " ".join(i["sentence"] for i in session.checklist)
        await play_turn(repo, session, transcript)
        try:
            await play_turn(repo, session, "again?")
            raised = False
        except ValueError:
            raised = True
        assert raised


class TestVictoryEffects:
    def test_effects_match_spec(self):
        effects = victory_effects()
        assert effects["badge"] == "feynman_boss_victory"
        assert effects["xp_bonus"] == 200
        assert effects["bkt_mastery_floor"] == 0.85
        assert effects["fsrs_shield_hp"] == 100
