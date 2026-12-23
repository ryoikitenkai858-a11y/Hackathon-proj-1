"""Quest stream (SSE) + submit routes (spec §10).

POST /nodes/{node_id}/quest/stream — runs the LangGraph QuestGenState and
streams trace events (`rewriting → retrieving → reranking → crag_gate →
verifying_sympy → ready`) then the final VerifiedQuestCard.

POST /quests/{quest_id}/submit — telemetry → LA-BKT + FSRS + Policy Engine →
feedback + live skill-tree mutations (side-quest spawn, code-mix shift,
modality switch) + adaptation_logs entry.
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any, AsyncIterator

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.adaptive.bkt import BKTParams, Observation, update as bkt_update
from app.adaptive.fsrs_engine import (
    new_card,
    rate_interaction,
    read_shield,
    review as fsrs_review,
    deserialize_card,
    serialize_card,
)
from app.adaptive.policy import (
    LearnerAdaptationState,
    TelemetryEvent,
    build_adaptation_log_entry,
    evaluate as policy_evaluate,
)
from app.agents.quest_graph import STEP_LABELS, QuestContext, build_quest_graph
from app.deps import get_embedder, get_llm, get_repository, get_vector_store
from app.routers.campaigns import DEFAULT_EMAIL, resolve_user
from app.repositories import (
    AdaptationLogRecord,
    EdgeRecord,
    LearnerStateRecord,
    NodeRecord,
    TelemetryRecord,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["quests"])


def _sse(event: str, data: dict[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n".encode()


class QuestStreamBody(BaseModel):
    user_query: str = ""
    goal_text: str = ""


@router.post("/nodes/{node_id}/quest/stream")
async def stream_quest(
    node_id: str,
    body: QuestStreamBody,
    x_user_email: str | None = Header(default=None),
    repo=Depends(get_repository),
    llm=Depends(get_llm),
    embedder=Depends(get_embedder),
    store=Depends(get_vector_store),
):
    node = await repo.get_node(node_id)
    if node is None:
        raise HTTPException(404, "node not found")
    campaign = await repo.get_campaign(node.campaign_id)
    user = await resolve_user(repo, x_user_email)
    state = await repo.get_learner_state(user.id, node.id)

    from app.voice import indic_voice

    ctx = QuestContext(
        repo=repo,
        embedder=embedder,
        store=store,
        llm=llm,
        voice=indic_voice,
    )
    graph = build_quest_graph(ctx)

    initial = {
        "user_id": user.id,
        "campaign_id": node.campaign_id,
        "node_id": node.id,
        "goal_text": body.goal_text or (campaign.goal_text if campaign else ""),
        "user_query": body.user_query or node.title_en,
        "learner_profile": {
            "lang": user.native_lang,
            "code_mix_native_pct": state.current_code_mix_pct if state else 70,
            "modality": state.current_modality if state else "TEXT",
            "chunk_level": user.chunk_level,
            "focus_mode": bool((user.accessibility_prefs or {}).get("calm_mode")),
            "recent_misconceptions": [],
        },
        "retry_count": 0,
        "trace_events": [],
        "status": "OK",
    }

    from app.agents.llm_router import span as trace_span

    async def event_gen() -> AsyncIterator[bytes]:
        final_state: dict[str, Any] = {}
        try:
            async with trace_span(
                "quest_graph",
                node_id=node_id,
                user_query=(body.user_query or "")[:120],
            ):
                async for update in graph.astream(initial, stream_mode="updates"):
                    for node_name, node_state in update.items():
                        if not isinstance(node_state, dict):
                            continue
                        final_state.update(node_state)
                        label = STEP_LABELS.get(node_name, node_name)
                        last_trace = (node_state.get("trace_events") or [{}])[-1]
                        yield _sse(
                            "trace",
                            {
                                "step": label,
                                "node": node_name,
                                "detail": last_trace.get("detail", ""),
                            },
                        )
        except Exception as exc:
            logger.exception("quest graph failed")
            yield _sse(
                "error",
                {"status": "ERROR", "detail": str(exc)[:500]},
            )
            return

        status = final_state.get("status", "ERROR")
        if status == "INSUFFICIENT_SOURCES":
            yield _sse(
                "insufficient",
                {
                    "status": status,
                    "message": (
                        "No verified sources for this query — upload your "
                        "syllabus/PDF or narrow the goal."
                    ),
                },
            )
        elif status == "ERROR":
            yield _sse("error", {"status": status,
                                 "detail": final_state.get("error_detail", "")})
        else:
            # citation sources for the client's `[NCERT p.N ✓]` pills
            sources = [
                {
                    "chunk_id": c.get("point_id"),
                    "doc_id": c.get("doc_id"),
                    "page_number": c.get("page_number"),
                    "bbox": c.get("bbox"),
                    "section_path": c.get("section_path"),
                    "score": c.get("score"),
                    "text": (c.get("text") or "")[:200],
                }
                for c in (final_state.get("retrieved_children") or [])
            ]
            yield _sse(
                "quest_ready",
                {
                    "status": "OK",
                    "quest": final_state.get("final_quest"),
                    "crag_verdict": final_state.get("crag_verdict"),
                    "grounding": final_state.get("grounding_result"),
                    "sympy": {
                        k: v
                        for k, v in (final_state.get("sympy_result") or {}).items()
                        if k != "script"
                    },
                    "parity": final_state.get("parity_result"),
                    "sources": sources,
                    "generation_latency_ms": final_state.get(
                        "generation_latency_ms", 0
                    ),
                },
            )

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


class SubmitBody(BaseModel):
    is_correct: bool
    selected_option_id: str | None = None
    misconception_tag: str | None = None
    response_time_ms: int = Field(default=0, ge=0)
    dwell_time_ms: int = Field(default=0, ge=0)
    expected_time_ms: int = Field(default=0, ge=0)
    translate_tap_count: int = Field(default=0, ge=0)
    translated_terms: list[str] = Field(default_factory=list)
    audio_replay_count: int = Field(default=0, ge=0)
    hint_level_used: int = Field(default=0, ge=0, le=3)
    modality_shown: str = "TEXT"
    confidence_self_rating: int | None = Field(default=None, ge=1, le=3)


async def perform_submit(repo, user, quest_id: str, body: SubmitBody) -> dict:
    """Shared submit path — used by the live endpoint and by
    `/telemetry/sync-batch` when replaying offline-queued events."""
    quest = await repo.get_quest(quest_id)
    if quest is None:
        raise HTTPException(404, "quest not found")
    node = await repo.get_node(quest.node_id)
    if node is None:
        raise HTTPException(404, "node not found")

    state = await repo.get_learner_state(user.id, node.id)
    if state is None:
        state = LearnerStateRecord(
            id=str(uuid.uuid4()), user_id=user.id, node_id=node.id
        )

    # 1) persist telemetry event
    telemetry = await repo.add_telemetry(
        TelemetryRecord(
            id=str(uuid.uuid4()),
            user_id=user.id,
            campaign_id=node.campaign_id,
            node_id=node.id,
            quest_id=quest.id,
            is_correct=body.is_correct,
            selected_option_id=body.selected_option_id,
            misconception_tag=body.misconception_tag,
            response_time_ms=body.response_time_ms,
            dwell_time_ms=body.dwell_time_ms,
            expected_time_ms=body.expected_time_ms,
            translate_tap_count=body.translate_tap_count,
            translated_terms=body.translated_terms,
            audio_replay_count=body.audio_replay_count,
            hint_level_used=body.hint_level_used,
            modality_shown=body.modality_shown,
            code_mix_native_pct=state.current_code_mix_pct,
        )
    )

    # 2) LA-BKT update
    obs = Observation(
        is_correct=body.is_correct,
        translate_tap_count=body.translate_tap_count,
        audio_replay_count=body.audio_replay_count,
        response_time_ms=body.response_time_ms,
    )
    bkt_before = state.bkt_mastery
    bkt = bkt_update(obs, bkt_before, BKTParams())
    slip_before = state.bkt_slip_eff
    state.bkt_mastery = bkt.p_after
    state.bkt_slip_eff = bkt.p_slip_eff

    # 3) FSRS → Shield HP
    card = deserialize_card(state.fsrs_state) if state.fsrs_state else new_card()
    rating = rate_interaction(
        obs, hint_level_used=body.hint_level_used,
        expected_time_ms=body.expected_time_ms,
    )
    card, _log = fsrs_review(card, rating)
    reading = read_shield(card)
    state.fsrs_state = serialize_card(card)
    state.fsrs_shield_hp = reading.hp
    state.fsrs_due_at = getattr(card, "due", None)

    # 4) rolling window → policy engine
    recent = await repo.recent_telemetry(user.id, node.id, limit=4)
    window = [
        TelemetryEvent(
            is_correct=t.is_correct,
            response_time_ms=t.response_time_ms,
            dwell_time_ms=t.dwell_time_ms,
            expected_time_ms=t.expected_time_ms,
            translate_tap_count=t.translate_tap_count,
            translated_terms=tuple(t.translated_terms),
            audio_replay_count=t.audio_replay_count,
            hint_level_used=t.hint_level_used,
            misconception_tag=t.misconception_tag,
            modality_shown=t.modality_shown,
            code_mix_native_pct=t.code_mix_native_pct,
        )
        for t in recent
    ]
    policy_state = LearnerAdaptationState(
        code_mix_native_pct=state.current_code_mix_pct,
        modality=state.current_modality,
        chunk_level=user.chunk_level,
    )
    result = policy_evaluate(window, policy_state)

    # 5) apply mutations
    log_id = str(uuid.uuid4())
    mutated_nodes: list[dict[str, Any]] = []
    mutated_edges: list[dict[str, Any]] = []
    unlocked: list[str] = []
    side_effects: dict[str, Any] = {"chunk_level": result.new_state.chunk_level}

    state.current_code_mix_pct = result.new_state.code_mix_native_pct
    state.current_modality = result.new_state.modality

    for action in result.actions:
        if action.type == "SPAWN_SIDE_QUEST":
            sq = NodeRecord(
                id=str(uuid.uuid4()),
                campaign_id=node.campaign_id,
                slug=f"sq-{action.diff.get('misconception_tag', 'gap').lower()}",
                title_en=(
                    f"Side-Quest: {action.diff.get('misconception_tag', 'gap')}"
                    " remediation"
                ),
                description_simple=action.label,
                node_type="SIDE_QUEST",
                tier_level=max(0, node.tier_level),
                position_x=node.position_x - 0.5,
                position_y=node.position_y + 0.5,
                bloom_level="Understand",
                estimated_minutes=2,
                source_refs=list(node.source_refs),
                spawned_by_log_id=log_id,
            )
            await repo.add_node(sq)
            await repo.save_learner_state(
                LearnerStateRecord(
                    id=str(uuid.uuid4()),
                    user_id=user.id,
                    node_id=sq.id,
                    status="UNLOCKED",
                    current_code_mix_pct=state.current_code_mix_pct,
                )
            )
            edge = EdgeRecord(
                id=str(uuid.uuid4()),
                campaign_id=node.campaign_id,
                source_node_id=sq.id,
                target_node_id=node.id,
                edge_type="REMEDIAL_INJECT",
            )
            await repo.add_edge(edge)
            mutated_nodes.append(
                {"type": "SPAWN_SIDE_QUEST", "node": _node_view(sq),
                 "label": action.label}
            )
            mutated_edges.append(
                {"type": "REMEDIAL_INJECT", "edge": _edge_view(edge)}
            )
        elif action.type == "SHIFT_CODE_MIX":
            mutated_nodes.append(
                {"type": "SHIFT_CODE_MIX", "label": action.label, **action.diff}
            )
        elif action.type == "SWITCH_MODALITY":
            mutated_nodes.append(
                {"type": "SWITCH_MODALITY", "label": action.label, **action.diff}
            )
        elif action.type in ("SET_CHUNK_LEVEL", "OFFER_CALM_MODE",
                             "ADD_VOCAB_LOOT", "FAST_TRACK"):
            mutated_nodes.append({"type": action.type, "label": action.label,
                                  **action.diff})

    # 6) counters + mastery unlocks
    if body.is_correct:
        state.consecutive_correct += 1
        state.consecutive_wrong = 0
    else:
        state.consecutive_wrong += 1
        state.consecutive_correct = 0
    state.attempts_count += 1

    if bkt.mastery_state.value == "MASTERED" and state.status != "MASTERED":
        state.status = "MASTERED"
        edges = await repo.list_edges(node.campaign_id)
        for edge in edges:
            if edge.source_node_id == node.id:
                child_state = await repo.get_learner_state(user.id, edge.target_node_id)
                if child_state is None:
                    child_state = LearnerStateRecord(
                        id=str(uuid.uuid4()),
                        user_id=user.id,
                        node_id=edge.target_node_id,
                    )
                if child_state.status == "LOCKED":
                    child_state.status = "UNLOCKED"
                    unlocked.append(edge.target_node_id)
                await repo.save_learner_state(child_state)
    elif bkt.mastery_state.value == "STRUGGLING":
        state.status = "STRUGGLING"
    else:
        state.status = "LEARNING"

    await repo.save_learner_state(state)

    # 7) adaptation log
    entry = build_adaptation_log_entry(
        result,
        bkt_before=bkt_before,
        bkt_after=bkt.p_after,
        slip_before=slip_before,
        slip_after=bkt.p_slip_eff,
        fsrs_next_review_hours=_next_review_hours(card),
        log_id=log_id,
    )
    await repo.add_adaptation_log(
        AdaptationLogRecord(
            id=log_id,
            user_id=user.id,
            campaign_id=node.campaign_id,
            node_id=node.id,
            telemetry_event_id=telemetry.id,
            diagnosis_tags=entry["diagnoses"],
            bkt_before=entry["bkt_delta"]["before"],
            bkt_after=entry["bkt_delta"]["after"],
            slip_before=slip_before,
            slip_after=bkt.p_slip_eff,
            fsrs_next_review_hours=entry["fsrs_update"]["next_review_hours"],
            actions_taken=entry["actions"],
        )
    )

    # 8) feedback
    feedback = _feedback(quest, body)
    xp = 0
    if body.is_correct:
        xp = int((quest.payload or {}).get("xp_reward", 50))
        user.xp_total += xp

    return {
        "feedback": feedback,
        "xp_earned": xp,
        "bkt_update": {
            "before": bkt_before,
            "after": bkt.p_after,
            "slip_eff": bkt.p_slip_eff,
            "lexical_friction": bkt.lexical_friction,
            "mastery_state": bkt.mastery_state.value,
            "fast_guess": bkt.fast_guess_flag,
        },
        "fsrs_update": {
            "shield_hp": reading.hp,
            "shield_state": reading.state.value,
            "rating": int(rating),
            "next_review_hours": _next_review_hours(card),
        },
        "adaptation_log": entry,
        "mutated_nodes": mutated_nodes,
        "mutated_edges": mutated_edges,
        "unlocked_node_ids": unlocked,
        "side_effects": side_effects,
    }


@router.post("/quests/{quest_id}/submit")
async def submit_quest(
    quest_id: str,
    body: SubmitBody,
    x_user_email: str | None = Header(default=None),
    repo=Depends(get_repository),
):
    user = await resolve_user(repo, x_user_email)
    return await perform_submit(repo, user, quest_id, body)


class SyncEvent(BaseModel):
    quest_id: str
    body: SubmitBody


class SyncBatchBody(BaseModel):
    events: list[SyncEvent] = Field(default_factory=list, max_length=100)


@router.post("/telemetry/sync-batch")
async def telemetry_sync_batch(
    batch: SyncBatchBody,
    x_user_email: str | None = Header(default=None),
    repo=Depends(get_repository),
):
    """Replay telemetry queued while offline (spec §11.5 pendingTelemetry →
    auto-sync on reconnect). Each event runs the exact submit pipeline."""
    user = await resolve_user(repo, x_user_email)
    results: list[dict[str, Any]] = []
    for ev in batch.events:
        try:
            res = await perform_submit(repo, user, ev.quest_id, ev.body)
            results.append(
                {
                    "quest_id": ev.quest_id,
                    "ok": True,
                    "xp_earned": res.get("xp_earned", 0),
                    "mastery_state": res["bkt_update"]["mastery_state"],
                }
            )
        except HTTPException as exc:
            results.append(
                {"quest_id": ev.quest_id, "ok": False, "detail": exc.detail}
            )
    return {
        "synced": sum(1 for r in results if r.get("ok")),
        "failed": sum(1 for r in results if not r.get("ok")),
        "results": results,
    }


def _feedback(quest, body: SubmitBody) -> str:
    challenge = (quest.payload or {}).get("challenge") or {}
    options = {str(o.get("id")): o for o in challenge.get("options", [])}
    if body.is_correct:
        correct = options.get(str(body.selected_option_id), {})
        return str(correct.get("feedback") or "Correct! Well reasoned. 🎉")
    chosen = options.get(str(body.selected_option_id), {})
    if chosen.get("feedback"):
        return str(chosen["feedback"])
    if body.misconception_tag:
        return (
            f"Not quite — this touches a known misconception "
            f"({body.misconception_tag}). A remedial side-quest is ready."
        )
    return "Not quite — review the card and try once more. You've got this."


def _next_review_hours(card) -> float | None:
    try:
        from datetime import datetime, timezone

        due = getattr(card, "due", None)
        if due is None:
            return None
        now = datetime.now(timezone.utc)
        if due.tzinfo is None:
            from datetime import timezone as tz

            due = due.replace(tzinfo=tz.utc)
        return round((due - now).total_seconds() / 3600, 2)
    except Exception:
        return None


def _node_view(n: NodeRecord) -> dict[str, Any]:
    return {
        "id": n.id,
        "campaign_id": n.campaign_id,
        "title_en": n.title_en,
        "node_type": n.node_type,
        "tier_level": n.tier_level,
        "position_x": n.position_x,
        "position_y": n.position_y,
        "spawned_by_log_id": n.spawned_by_log_id,
    }


def _edge_view(e: EdgeRecord) -> dict[str, Any]:
    return {
        "id": e.id,
        "source": e.source_node_id,
        "target": e.target_node_id,
        "edge_type": e.edge_type,
    }
