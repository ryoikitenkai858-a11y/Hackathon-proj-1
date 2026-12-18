"""Feynman Voice Boss routes (spec §10)."""
from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.adaptive.boss_fight import play_turn, start_boss, victory_effects
from app.deps import get_llm, get_repository
from app.routers.campaigns import resolve_user
from app.repositories import LearnerStateRecord

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["boss"])


class BossTurnBody(BaseModel):
    transcript: str = Field(min_length=1, max_length=4000)


@router.post("/nodes/{node_id}/boss/start", status_code=201)
async def boss_start(
    node_id: str,
    x_user_email: str | None = Header(default=None),
    repo=Depends(get_repository),
    llm=Depends(get_llm),
):
    node = await repo.get_node(node_id)
    if node is None:
        raise HTTPException(404, "node not found")
    user = await resolve_user(repo, x_user_email)

    texts = await repo.get_chunk_texts(node.source_refs)
    context_texts = list(texts.values())
    if not context_texts:
        # Checklist context falls back to corpus retrieval (verified chunks)
        # so the extractive grader grades against real concept sentences.
        try:
            from app.deps import get_embedder, get_vector_store

            embedder = get_embedder()
            store = get_vector_store()
            query_emb = await embedder.embed_query(node.title_en)
            hits = await store.search_dense(query_emb.dense, top_k=4)
            context_texts = [
                str(h.payload.get("text", ""))
                for h in hits
                if h.payload.get("text")
            ]
        except Exception as exc:
            logger.warning("boss corpus retrieval failed: %s", exc)
    context_texts = context_texts or [
        node.description_simple or node.title_en
    ]

    session = await start_boss(
        repo,
        user_id=user.id,
        node_id=node.id,
        context_texts=context_texts,
        llm=llm,
        node_title=node.title_en,
    )
    return {
        "session": _session_dict(session),
        "checklist": session.checklist,
        "boss_hp": session.boss_hp,
        "max_rounds": 3,
    }


@router.post("/boss/{session_id}/turn")
async def boss_turn(
    session_id: str,
    request: Request,
    x_user_email: str | None = Header(default=None),
    repo=Depends(get_repository),
    llm=Depends(get_llm),
):
    """Accepts JSON {transcript} OR multipart (audio file + optional
    transcript) — parsed manually so both content types work."""
    session = await repo.get_boss_session(session_id)
    if session is None:
        raise HTTPException(404, "boss session not found")
    user = await resolve_user(repo, x_user_email)

    content_type = (request.headers.get("content-type") or "").lower()
    transcript = ""
    stt_provider = "text"
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        transcript = str(form.get("transcript") or "")
        upload = form.get("file")
        if upload is not None and hasattr(upload, "read"):
            from app.voice import indic_voice

            audio = await upload.read()
            stt = await indic_voice.stt(
                audio, filename=getattr(upload, "filename", "audio.webm")
            )
            if stt.text:
                transcript = stt.text
                stt_provider = stt.provider
            else:
                raise HTTPException(
                    422,
                    detail={
                        "message": "server-side STT unavailable — send "
                        "`transcript` captured via the browser Web Speech API",
                        "fallback": stt.fallback,
                    },
                )
    else:
        try:
            payload = await request.json()
        except Exception:
            payload = {}
        transcript = str(payload.get("transcript") or "")

    if not transcript.strip():
        raise HTTPException(422, "empty transcript")

    state = await repo.get_learner_state(user.id, session.node_id)
    native_pct = state.current_code_mix_pct if state else 70
    lang = user.native_lang

    result = await play_turn(
        repo, session, transcript, llm=llm, native_pct=native_pct, lang=lang
    )

    # NPC voice reply (graceful: browser fallback when no TTS configured)
    audio_url = None
    try:
        from app.voice import indic_voice

        tts = await indic_voice.tts(result.npc_reply_text[:400], lang=lang)
        audio_url = tts.url
    except Exception as exc:
        logger.warning("NPC TTS failed: %s", exc)

    response: dict[str, Any] = {
        "transcript": result.transcript,
        "stt_provider": stt_provider,
        "checklist_updates": [
            {"item_id": g.item_id, "grade": g.grade, "note": g.note}
            for g in result.grades
        ],
        "damage_dealt": result.damage_dealt,
        "boss_hp_remaining": result.boss_hp_remaining,
        "npc_reply_text": result.npc_reply_text,
        "npc_reply_audio_url": audio_url,
        "status": result.status,
        "grader": result.grader,
        "round": session.round_num,
    }

    # VICTORY effects (spec §6.5)
    if result.status == "VICTORY":
        effects = victory_effects()
        if state is None:
            state = LearnerStateRecord(
                id=str(uuid.uuid4()), user_id=user.id, node_id=session.node_id
            )
        state.bkt_mastery = max(state.bkt_mastery, effects["bkt_mastery_floor"])
        state.fsrs_shield_hp = effects["fsrs_shield_hp"]
        state.status = "MASTERED"
        await repo.save_learner_state(state)
        response["victory"] = effects

    return response


def _session_dict(s) -> dict[str, Any]:
    return {
        "id": s.id,
        "node_id": s.node_id,
        "boss_hp": s.boss_hp,
        "round_num": s.round_num,
        "status": s.status,
        "turns_played": len(s.turns),
    }
