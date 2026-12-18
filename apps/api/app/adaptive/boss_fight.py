"""Feynman Voice Boss Fight — 4-item checklist rubric engine (spec §6.5).

Boss starts at 100 HP. Verified parent chunks yield a 4-item Required Concept
Checklist. Each turn the student's explanation (voice→STT or text) is graded
per item: COVERED (25 dmg) | PARTIAL (12) | MISSING (0) | MISCONCEPTION
(counter-hint). Max 3 rounds; HP <= 25 → VICTORY (badge, XP, BKT >= 0.85,
FSRS Shield HP = 100%).

Grading uses TIER_HEAVY when an LLM is configured; otherwise a clearly-labeled
extractive keyword grader (no fabricated AI on the live path).
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from app.agents.llm_router import TIER_HEAVY, span
from app.repositories import BossSessionRecord

logger = logging.getLogger(__name__)

MAX_ROUNDS = 3
BOSS_HP = 100
DAMAGE_COVERED = 25
DAMAGE_PARTIAL = 12
VICTORY_HP_FLOOR = 25

_STOPWORDS = frozenset(
    "a an the is are was were be been of in on at to for and or not no "
    "it this that with as by from we you they he she i".split()
)


def _keywords(text: str) -> set[str]:
    return {
        w for w in re.findall(r"[a-z']+", text.lower()) if w not in _STOPWORDS and len(w) > 2
    }


def build_checklist_from_texts(texts: list[str]) -> list[dict[str, Any]]:
    """Deterministic extractive checklist: pick 4 concept-bearing sentences
    from the verified parent chunks (used when no LLM is configured)."""
    candidates: list[tuple[int, str]] = []
    for text in texts:
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            sentence = sentence.strip()
            if 40 <= len(sentence) <= 240:
                kws = _keywords(sentence)
                if len(kws) >= 3:
                    candidates.append((len(kws), sentence))
    candidates.sort(key=lambda item: -item[0])
    picked: list[str] = []
    seen: set[str] = set()
    for _, sentence in candidates:
        key = sentence[:40]
        if key in seen:
            continue
        seen.add(key)
        picked.append(sentence)
        if len(picked) == 4:
            break
    while len(picked) < 4:
        picked.append(
            f"Explain the key idea behind concept point {len(picked) + 1} "
            "in your own words."
        )
    return [
        {
            "id": f"item{i + 1}",
            "concept": sent[:80],
            "sentence": sent,
            "keywords": sorted(_keywords(sent))[:8],
        }
        for i, sent in enumerate(picked)
    ]


async def generate_checklist(
    context_texts: list[str], *, llm=None, node_title: str = ""
) -> list[dict[str, Any]]:
    """4-item Required Concept Checklist from verified parent chunks."""
    if llm is not None and llm.available and context_texts:
        try:
            async with span("boss_checklist", chunks=len(context_texts)):
                result = await llm.complete_json(
                    "From these verified textbook excerpts, extract EXACTLY 4 "
                    "required concepts a learner must explain to master: "
                    f"{node_title}\n\n"
                    + "\n".join(t[:600] for t in context_texts[:4])
                    + '\nReturn JSON {"items": [{"id", "concept", "keywords"}]} '
                    "with exactly 4 items.",
                    tier=TIER_HEAVY,
                )
            items = result.get("items", [])
            if len(items) >= 4:
                normalized = []
                for i, item in enumerate(items[:4]):
                    normalized.append(
                        {
                            "id": str(item.get("id", f"item{i + 1}")),
                            "concept": str(item.get("concept", ""))[:120],
                            "sentence": str(item.get("concept", "")),
                            "keywords": [
                                str(k) for k in (item.get("keywords") or [])
                            ][:8],
                        }
                    )
                return normalized
        except Exception as exc:
            logger.warning("LLM checklist failed, extractive fallback: %s", exc)
    return build_checklist_from_texts(context_texts)


@dataclass
class GradeResult:
    item_id: str
    grade: str  # COVERED | PARTIAL | MISSING | MISCONCEPTION
    damage: int
    note: str = ""


@dataclass
class TurnResult:
    transcript: str
    grades: list[GradeResult]
    damage_dealt: int
    boss_hp_remaining: int
    npc_reply_text: str
    npc_reply_audio_url: str | None
    status: str  # IN_PROGRESS | VICTORY | RETRY
    grader: str  # llm | extractive_fallback


def _lexical_grade(item: dict[str, Any], transcript: str) -> GradeResult:
    keywords = [str(k).lower() for k in item.get("keywords", [])]
    if not keywords:
        return GradeResult(item["id"], "MISSING", 0)
    present = sum(1 for k in keywords if k in transcript.lower())
    ratio = present / len(keywords)
    if ratio >= 0.6:
        return GradeResult(item["id"], "COVERED", DAMAGE_COVERED)
    if ratio >= 0.3:
        return GradeResult(item["id"], "PARTIAL", DAMAGE_PARTIAL)
    return GradeResult(item["id"], "MISSING", 0)


async def grade_transcript(
    transcript: str,
    checklist: list[dict[str, Any]],
    *,
    llm=None,
    native_pct: int = 70,
    lang: str = "ta",
) -> tuple[list[GradeResult], str, str]:
    """Grade one explanation against the checklist.

    Returns (grades, npc_reply_text, grader_mode).
    """
    grader = "extractive_fallback"
    grades: list[GradeResult] = []
    if llm is not None and llm.available:
        try:
            async with span("boss_rubric", items=len(checklist)):
                result = await llm.complete_json(
                    "Grade the learner's explanation against each required "
                    "concept. Grades: COVERED (full), PARTIAL (mentions but "
                    "incomplete), MISSING (absent), MISCONCEPTION (wrong idea). "
                    'Return JSON {"grades": [{"item_id", "grade", "note"}], '
                    '"npc_reply": "one warm Socratic follow-up question in the '
                    'learner mix".\n'
                    f"Items: {[(i['id'], i['concept']) for i in checklist]}\n"
                    f"Transcript: {transcript[:2000]}",
                    tier=TIER_HEAVY,
                )
            by_id = {str(g.get("item_id")): g for g in result.get("grades", [])}
            damage_map = {
                "COVERED": DAMAGE_COVERED,
                "PARTIAL": DAMAGE_PARTIAL,
                "MISSING": 0,
                "MISCONCEPTION": 0,
            }
            for item in checklist:
                entry = by_id.get(item["id"], {})
                grade = str(entry.get("grade", "MISSING")).upper()
                if grade not in damage_map:
                    grade = "MISSING"
                grades.append(
                    GradeResult(
                        item["id"],
                        grade,
                        damage_map[grade],
                        str(entry.get("note", "")),
                    )
                )
            npc = str(result.get("npc_reply", "")) or _fallback_npc(
                grades, checklist, native_pct, lang
            )
            return grades, npc, "llm"
        except Exception as exc:
            logger.warning("LLM rubric failed, extractive grader: %s", exc)

    grades = [_lexical_grade(item, transcript) for item in checklist]
    npc = _fallback_npc(grades, checklist, native_pct, lang)
    return grades, npc, grader


def _fallback_npc(
    grades: list[GradeResult],
    checklist: list[dict[str, Any]],
    native_pct: int,
    lang: str,
) -> str:
    """Warm Socratic follow-up for uncovered items, respecting code-mix."""
    missing = [
        g for g in grades if g.grade in ("MISSING", "PARTIAL", "MISCONCEPTION")
    ]
    if not missing:
        return (
            "Excellent! You covered every required concept. "
            "Nandri! 🎉"
            if lang == "ta" and native_pct >= 50
            else "Excellent — every required concept covered!"
        )
    item = next(i for i in checklist if i["id"] == missing[0].item_id)
    en = f"Tell me more about: {item['concept'][:100]} — what makes it true?"
    if lang == "ta" and native_pct >= 50:
        return f"Idhu pathi konjam solunga — {item['concept'][:80]} ena kattudhu? (Try in your own words)"
    return en


async def start_boss(
    repo,
    *,
    user_id: str,
    node_id: str,
    context_texts: list[str],
    llm=None,
    node_title: str = "",
) -> BossSessionRecord:
    checklist = await generate_checklist(
        context_texts, llm=llm, node_title=node_title
    )
    session = BossSessionRecord(
        id=str(uuid.uuid4()),
        user_id=user_id,
        node_id=node_id,
        boss_hp=BOSS_HP,
        round_num=1,
        checklist=checklist,
        turns=[],
        status="IN_PROGRESS",
    )
    return await repo.save_boss_session(session)


async def play_turn(
    repo,
    session: BossSessionRecord,
    transcript: str,
    *,
    llm=None,
    native_pct: int = 70,
    lang: str = "ta",
) -> TurnResult:
    if session.status != "IN_PROGRESS":
        raise ValueError(f"boss session already finished: {session.status}")

    grades, npc, grader = await grade_transcript(
        transcript, session.checklist, llm=llm, native_pct=native_pct, lang=lang
    )
    damage = sum(g.damage for g in grades)
    session.boss_hp = max(0, session.boss_hp - damage)
    session.turns.append(
        {
            "round": session.round_num,
            "transcript": transcript[:1000],
            "grades": [
                {"item_id": g.item_id, "grade": g.grade, "note": g.note}
                for g in grades
            ],
            "damage": damage,
            "boss_hp": session.boss_hp,
        }
    )

    if session.boss_hp <= VICTORY_HP_FLOOR:
        session.status = "VICTORY"
    elif session.round_num >= MAX_ROUNDS:
        session.status = "RETRY"
    else:
        session.round_num += 1
        session.status = "IN_PROGRESS"

    await repo.save_boss_session(session)
    return TurnResult(
        transcript=transcript,
        grades=grades,
        damage_dealt=damage,
        boss_hp_remaining=session.boss_hp,
        npc_reply_text=npc,
        npc_reply_audio_url=None,  # filled by router via voice.tts
        status=session.status,
        grader=grader,
    )


def victory_effects() -> dict[str, Any]:
    """Post-victory learner-state effects (spec §6.5)."""
    return {
        "badge": "feynman_boss_victory",
        "xp_bonus": 200,
        "bkt_mastery_floor": 0.85,
        "fsrs_shield_hp": 100,
    }
