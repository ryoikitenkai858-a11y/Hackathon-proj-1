"""PostgresRepository — live persistence against the spec §8.1 tables."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session_factory
from app.db import models as m
from app.repositories import (
    AdaptationLogRecord,
    BossSessionRecord,
    CampaignRecord,
    EdgeRecord,
    LearnerStateRecord,
    NodeRecord,
    QuestRecord,
    TelemetryRecord,
    UserRecord,
)


def _uuid() -> str:
    return str(uuid.uuid4())


class PostgresRepository:
    """Async SQLAlchemy implementation of the Repository protocol."""

    def __init__(self, session_factory=None):
        self._factory = session_factory or get_session_factory

    async def _session(self) -> AsyncSession:
        return self._factory()()

    # ---- users -----------------------------------------------------------
    async def get_or_create_user(self, email: str, **kwargs: Any) -> UserRecord:
        async with await self._session() as session:
            result = await session.execute(select(m.User).where(m.User.email == email))
            user = result.scalar_one_or_none()
            if user is None:
                user = m.User(
                    id=uuid.uuid4(),
                    email=email,
                    display_name=kwargs.get("display_name", ""),
                    native_lang=kwargs.get("native_lang", "ta"),
                    target_lang=kwargs.get("target_lang", "en"),
                    code_mix_native_pct=kwargs.get("code_mix_native_pct", 70),
                    preferred_modality=kwargs.get("preferred_modality", "TEXT"),
                    chunk_level=kwargs.get("chunk_level", "STANDARD"),
                    baseline_wpm=kwargs.get("baseline_wpm", 140),
                    accessibility_prefs=kwargs.get("accessibility_prefs", {}),
                )
                session.add(user)
                await session.commit()
                await session.refresh(user)
            return UserRecord(
                id=str(user.id),
                email=user.email,
                display_name=user.display_name or "",
                native_lang=user.native_lang,
                target_lang=user.target_lang,
                code_mix_native_pct=user.code_mix_native_pct,
                preferred_modality=user.preferred_modality,
                chunk_level=user.chunk_level,
                baseline_wpm=user.baseline_wpm,
                accessibility_prefs=user.accessibility_prefs or {},
                xp_total=user.xp_total,
                streak_days=user.streak_days,
                level=user.level,
            )

    # ---- campaigns / graph ----------------------------------------------
    async def create_campaign(self, record: CampaignRecord) -> CampaignRecord:
        async with await self._session() as session:
            campaign = m.Campaign(
                id=uuid.UUID(record.id),
                user_id=uuid.UUID(record.user_id),
                title=record.title,
                goal_text=record.goal_text,
                doc_id=uuid.UUID(record.doc_id) if record.doc_id else None,
                target_days=record.target_days,
                native_lang=record.native_lang,
                status=record.status,
            )
            session.add(campaign)
            await session.commit()
            record.created_at = campaign.created_at
            return record

    async def get_campaign(self, campaign_id: str) -> CampaignRecord | None:
        async with await self._session() as session:
            result = await session.execute(
                select(m.Campaign).where(m.Campaign.id == uuid.UUID(campaign_id))
            )
            c = result.scalar_one_or_none()
            if c is None:
                return None
            return CampaignRecord(
                id=str(c.id),
                user_id=str(c.user_id),
                title=c.title,
                goal_text=c.goal_text,
                doc_id=str(c.doc_id) if c.doc_id else None,
                target_days=c.target_days,
                native_lang=c.native_lang,
                status=c.status,
                created_at=c.created_at,
            )

    async def list_campaigns(self, user_id: str) -> list[CampaignRecord]:
        async with await self._session() as session:
            result = await session.execute(
                select(m.Campaign).where(m.Campaign.user_id == uuid.UUID(user_id))
            )
            return [
                CampaignRecord(
                    id=str(c.id),
                    user_id=str(c.user_id),
                    title=c.title,
                    goal_text=c.goal_text,
                    doc_id=str(c.doc_id) if c.doc_id else None,
                    target_days=c.target_days,
                    native_lang=c.native_lang,
                    status=c.status,
                    created_at=c.created_at,
                )
                for c in result.scalars()
            ]

    async def add_node(self, record: NodeRecord) -> NodeRecord:
        async with await self._session() as session:
            session.add(
                m.ConceptNode(
                    id=uuid.UUID(record.id),
                    campaign_id=uuid.UUID(record.campaign_id),
                    slug=record.slug,
                    title_en=record.title_en,
                    title_native=record.title_native,
                    description_simple=record.description_simple,
                    node_type=record.node_type,
                    tier_level=record.tier_level,
                    position_x=record.position_x,
                    position_y=record.position_y,
                    bloom_level=record.bloom_level,
                    estimated_minutes=record.estimated_minutes,
                    source_refs=record.source_refs,
                    diagram_id=uuid.UUID(record.diagram_id)
                    if record.diagram_id
                    else None,
                    spawned_by_log_id=uuid.UUID(record.spawned_by_log_id)
                    if record.spawned_by_log_id
                    else None,
                )
            )
            await session.commit()
            return record

    async def get_node(self, node_id: str) -> NodeRecord | None:
        async with await self._session() as session:
            result = await session.execute(
                select(m.ConceptNode).where(m.ConceptNode.id == uuid.UUID(node_id))
            )
            n = result.scalar_one_or_none()
            if n is None:
                return None
            return self._node_record(n)

    async def list_nodes(self, campaign_id: str) -> list[NodeRecord]:
        async with await self._session() as session:
            result = await session.execute(
                select(m.ConceptNode).where(
                    m.ConceptNode.campaign_id == uuid.UUID(campaign_id)
                )
            )
            return [self._node_record(n) for n in result.scalars()]

    @staticmethod
    def _node_record(n: m.ConceptNode) -> NodeRecord:
        return NodeRecord(
            id=str(n.id),
            campaign_id=str(n.campaign_id),
            slug=n.slug,
            title_en=n.title_en,
            title_native=n.title_native or "",
            description_simple=n.description_simple or "",
            node_type=n.node_type,
            tier_level=n.tier_level,
            position_x=n.position_x,
            position_y=n.position_y,
            bloom_level=n.bloom_level,
            estimated_minutes=n.estimated_minutes,
            source_refs=list(n.source_refs or []),
            diagram_id=str(n.diagram_id) if n.diagram_id else None,
            spawned_by_log_id=str(n.spawned_by_log_id)
            if n.spawned_by_log_id
            else None,
        )

    async def add_edge(self, record: EdgeRecord) -> EdgeRecord:
        async with await self._session() as session:
            session.add(
                m.ConceptEdge(
                    id=uuid.UUID(record.id),
                    campaign_id=uuid.UUID(record.campaign_id),
                    source_node_id=uuid.UUID(record.source_node_id),
                    target_node_id=uuid.UUID(record.target_node_id),
                    edge_type=record.edge_type,
                )
            )
            await session.commit()
            return record

    async def list_edges(self, campaign_id: str) -> list[EdgeRecord]:
        async with await self._session() as session:
            result = await session.execute(
                select(m.ConceptEdge).where(
                    m.ConceptEdge.campaign_id == uuid.UUID(campaign_id)
                )
            )
            return [
                EdgeRecord(
                    id=str(e.id),
                    campaign_id=str(e.campaign_id),
                    source_node_id=str(e.source_node_id),
                    target_node_id=str(e.target_node_id),
                    edge_type=e.edge_type,
                )
                for e in result.scalars()
            ]

    # ---- learner state ---------------------------------------------------
    async def get_learner_state(
        self, user_id: str, node_id: str
    ) -> LearnerStateRecord | None:
        async with await self._session() as session:
            result = await session.execute(
                select(m.LearnerNodeState).where(
                    m.LearnerNodeState.user_id == uuid.UUID(user_id),
                    m.LearnerNodeState.node_id == uuid.UUID(node_id),
                )
            )
            s = result.scalar_one_or_none()
            if s is None:
                return None
            return LearnerStateRecord(
                id=str(s.id),
                user_id=str(s.user_id),
                node_id=str(s.node_id),
                status=s.status,
                bkt_mastery=s.bkt_mastery,
                bkt_slip_eff=s.bkt_slip_eff,
                fsrs_state=s.fsrs_state,
                fsrs_due_at=s.fsrs_due_at,
                fsrs_shield_hp=s.fsrs_shield_hp,
                attempts_count=s.attempts_count,
                consecutive_correct=s.consecutive_correct,
                consecutive_wrong=s.consecutive_wrong,
                current_modality=s.current_modality,
                current_code_mix_pct=s.current_code_mix_pct,
                updated_at=s.updated_at,
            )

    async def save_learner_state(self, record: LearnerStateRecord) -> None:
        async with await self._session() as session:
            existing = await session.execute(
                select(m.LearnerNodeState).where(
                    m.LearnerNodeState.user_id == uuid.UUID(record.user_id),
                    m.LearnerNodeState.node_id == uuid.UUID(record.node_id),
                )
            )
            s = existing.scalar_one_or_none()
            if s is None:
                s = m.LearnerNodeState(
                    id=uuid.UUID(record.id),
                    user_id=uuid.UUID(record.user_id),
                    node_id=uuid.UUID(record.node_id),
                )
                session.add(s)
            s.status = record.status
            s.bkt_mastery = record.bkt_mastery
            s.bkt_slip_eff = record.bkt_slip_eff
            s.fsrs_state = record.fsrs_state
            s.fsrs_due_at = record.fsrs_due_at
            s.fsrs_shield_hp = record.fsrs_shield_hp
            s.attempts_count = record.attempts_count
            s.consecutive_correct = record.consecutive_correct
            s.consecutive_wrong = record.consecutive_wrong
            s.current_modality = record.current_modality
            s.current_code_mix_pct = record.current_code_mix_pct
            await session.commit()

    # ---- quests / telemetry / logs ---------------------------------------
    async def save_quest(self, record: QuestRecord) -> QuestRecord:
        async with await self._session() as session:
            quest = m.Quest(
                id=uuid.UUID(record.id),
                user_id=uuid.UUID(record.user_id),
                node_id=uuid.UUID(record.node_id),
                payload=record.payload,
                audio_path=record.audio_path,
                crag_verdict=record.crag_verdict,
                grounding_score=record.grounding_score,
                sympy_verified=record.sympy_verified,
                sympy_script=record.sympy_script,
                generation_latency_ms=record.generation_latency_ms,
                llm_cost_usd=record.llm_cost_usd,
            )
            session.add(quest)
            await session.commit()
            record.created_at = quest.created_at
            return record

    async def list_learner_states(
        self, user_id: str, campaign_id: str | None = None
    ) -> list[LearnerStateRecord]:
        async with await self._session() as session:
            stmt = select(m.LearnerNodeState).where(
                m.LearnerNodeState.user_id == uuid.UUID(user_id)
            )
            if campaign_id is not None:
                stmt = stmt.join(
                    m.ConceptNode,
                    m.ConceptNode.id == m.LearnerNodeState.node_id,
                ).where(
                    m.ConceptNode.campaign_id == uuid.UUID(campaign_id)
                )
            result = await session.execute(stmt)
            return [
                LearnerStateRecord(
                    id=str(s.id),
                    user_id=str(s.user_id),
                    node_id=str(s.node_id),
                    status=s.status,
                    bkt_mastery=s.bkt_mastery,
                    bkt_slip_eff=s.bkt_slip_eff,
                    fsrs_state=s.fsrs_state,
                    fsrs_due_at=s.fsrs_due_at,
                    fsrs_shield_hp=s.fsrs_shield_hp,
                    attempts_count=s.attempts_count,
                    consecutive_correct=s.consecutive_correct,
                    consecutive_wrong=s.consecutive_wrong,
                    current_modality=s.current_modality,
                    current_code_mix_pct=s.current_code_mix_pct,
                    updated_at=s.updated_at,
                )
                for s in result.scalars()
            ]

    async def list_quests(self, campaign_id: str) -> list[QuestRecord]:
        async with await self._session() as session:
            result = await session.execute(
                select(m.Quest)
                .join(m.ConceptNode, m.ConceptNode.id == m.Quest.node_id)
                .where(m.ConceptNode.campaign_id == uuid.UUID(campaign_id))
            )
            return [
                QuestRecord(
                    id=str(q.id),
                    user_id=str(q.user_id),
                    node_id=str(q.node_id),
                    payload=q.payload,
                    audio_path=q.audio_path,
                    crag_verdict=q.crag_verdict,
                    grounding_score=q.grounding_score,
                    sympy_verified=q.sympy_verified,
                    sympy_script=q.sympy_script,
                    generation_latency_ms=q.generation_latency_ms,
                    llm_cost_usd=q.llm_cost_usd,
                    created_at=q.created_at,
                )
                for q in result.scalars()
            ]

    async def get_quest(self, quest_id: str) -> QuestRecord | None:
        async with await self._session() as session:
            result = await session.execute(
                select(m.Quest).where(m.Quest.id == uuid.UUID(quest_id))
            )
            q = result.scalar_one_or_none()
            if q is None:
                return None
            return QuestRecord(
                id=str(q.id),
                user_id=str(q.user_id),
                node_id=str(q.node_id),
                payload=q.payload,
                audio_path=q.audio_path,
                crag_verdict=q.crag_verdict,
                grounding_score=q.grounding_score,
                sympy_verified=q.sympy_verified,
                sympy_script=q.sympy_script,
                generation_latency_ms=q.generation_latency_ms,
                llm_cost_usd=q.llm_cost_usd,
                created_at=q.created_at,
            )

    async def add_telemetry(self, record: TelemetryRecord) -> TelemetryRecord:
        async with await self._session() as session:
            event = m.TelemetryEvent(
                id=uuid.UUID(record.id),
                user_id=uuid.UUID(record.user_id),
                campaign_id=uuid.UUID(record.campaign_id)
                if record.campaign_id
                else None,
                node_id=uuid.UUID(record.node_id) if record.node_id else None,
                quest_id=uuid.UUID(record.quest_id) if record.quest_id else None,
                is_correct=record.is_correct,
                selected_option_id=record.selected_option_id,
                misconception_tag=record.misconception_tag,
                response_time_ms=record.response_time_ms,
                dwell_time_ms=record.dwell_time_ms,
                expected_time_ms=record.expected_time_ms,
                translate_tap_count=record.translate_tap_count,
                translated_terms=record.translated_terms,
                audio_replay_count=record.audio_replay_count,
                hint_level_used=record.hint_level_used,
                modality_shown=record.modality_shown,
                code_mix_native_pct=record.code_mix_native_pct,
            )
            session.add(event)
            await session.commit()
            record.created_at = event.created_at
            return record

    async def recent_telemetry(
        self, user_id: str, node_id: str, limit: int = 10
    ) -> list[TelemetryRecord]:
        async with await self._session() as session:
            result = await session.execute(
                select(m.TelemetryEvent)
                .where(
                    m.TelemetryEvent.user_id == uuid.UUID(user_id),
                    m.TelemetryEvent.node_id == uuid.UUID(node_id),
                )
                .order_by(m.TelemetryEvent.created_at.desc())
                .limit(limit)
            )
            rows = list(reversed(result.scalars().all()))
            return [
                TelemetryRecord(
                    id=str(t.id),
                    user_id=str(t.user_id),
                    campaign_id=str(t.campaign_id) if t.campaign_id else None,
                    node_id=str(t.node_id) if t.node_id else None,
                    quest_id=str(t.quest_id) if t.quest_id else None,
                    is_correct=t.is_correct,
                    selected_option_id=t.selected_option_id,
                    misconception_tag=t.misconception_tag,
                    response_time_ms=t.response_time_ms,
                    dwell_time_ms=t.dwell_time_ms,
                    expected_time_ms=t.expected_time_ms,
                    translate_tap_count=t.translate_tap_count,
                    translated_terms=list(t.translated_terms or []),
                    audio_replay_count=t.audio_replay_count,
                    hint_level_used=t.hint_level_used,
                    modality_shown=t.modality_shown,
                    code_mix_native_pct=t.code_mix_native_pct,
                    created_at=t.created_at,
                )
                for t in rows
            ]

    async def add_adaptation_log(self, record: AdaptationLogRecord) -> None:
        async with await self._session() as session:
            session.add(
                m.AdaptationLog(
                    id=uuid.UUID(record.id),
                    user_id=uuid.UUID(record.user_id),
                    campaign_id=uuid.UUID(record.campaign_id)
                    if record.campaign_id
                    else None,
                    node_id=uuid.UUID(record.node_id) if record.node_id else None,
                    telemetry_event_id=uuid.UUID(record.telemetry_event_id)
                    if record.telemetry_event_id
                    else None,
                    diagnosis_tags=record.diagnosis_tags,
                    bkt_before=record.bkt_before,
                    bkt_after=record.bkt_after,
                    slip_before=record.slip_before,
                    slip_after=record.slip_after,
                    fsrs_next_review_hours=record.fsrs_next_review_hours,
                    actions_taken=record.actions_taken,
                )
            )
            await session.commit()

    async def list_adaptation_logs(
        self, campaign_id: str, limit: int = 100
    ) -> list[AdaptationLogRecord]:
        async with await self._session() as session:
            result = await session.execute(
                select(m.AdaptationLog)
                .where(m.AdaptationLog.campaign_id == uuid.UUID(campaign_id))
                .order_by(m.AdaptationLog.created_at.desc())
                .limit(limit)
            )
            rows = list(reversed(result.scalars().all()))
            return [
                AdaptationLogRecord(
                    id=str(log.id),
                    user_id=str(log.user_id),
                    campaign_id=str(log.campaign_id) if log.campaign_id else None,
                    node_id=str(log.node_id) if log.node_id else None,
                    telemetry_event_id=str(log.telemetry_event_id)
                    if log.telemetry_event_id
                    else None,
                    diagnosis_tags=list(log.diagnosis_tags or []),
                    bkt_before=log.bkt_before,
                    bkt_after=log.bkt_after,
                    slip_before=log.slip_before,
                    slip_after=log.slip_after,
                    fsrs_next_review_hours=log.fsrs_next_review_hours,
                    actions_taken=list(log.actions_taken or []),
                    created_at=log.created_at,
                )
                for log in rows
            ]

    # ---- boss ------------------------------------------------------------
    async def save_boss_session(self, record: BossSessionRecord) -> BossSessionRecord:
        async with await self._session() as session:
            existing = await session.execute(
                select(m.BossSession).where(m.BossSession.id == uuid.UUID(record.id))
            )
            s = existing.scalar_one_or_none()
            if s is None:
                s = m.BossSession(
                    id=uuid.UUID(record.id),
                    user_id=uuid.UUID(record.user_id),
                    node_id=uuid.UUID(record.node_id),
                )
                session.add(s)
            s.boss_hp = record.boss_hp
            s.round_num = record.round_num
            s.checklist = record.checklist
            s.turns = record.turns
            s.status = record.status
            await session.commit()
            return record

    async def get_boss_session(self, session_id: str) -> BossSessionRecord | None:
        async with await self._session() as session:
            result = await session.execute(
                select(m.BossSession).where(m.BossSession.id == uuid.UUID(session_id))
            )
            s = result.scalar_one_or_none()
            if s is None:
                return None
            return BossSessionRecord(
                id=str(s.id),
                user_id=str(s.user_id),
                node_id=str(s.node_id),
                boss_hp=s.boss_hp,
                round_num=s.round_num,
                checklist=list(s.checklist or []),
                turns=list(s.turns or []),
                status=s.status,
            )

    # ---- documents -------------------------------------------------------
    async def list_chunk_sections(self, doc_id: str) -> list[dict[str, Any]]:
        async with await self._session() as session:
            result = await session.execute(
                select(m.DocumentChunk).where(
                    m.DocumentChunk.doc_id == uuid.UUID(doc_id)
                )
            )
            sections: dict[str, list[str]] = {}
            order: list[str] = []
            for chunk in result.scalars():
                path = chunk.section_path or "introduction"
                if path not in sections:
                    sections[path] = []
                    order.append(path)
                sections[path].append(str(chunk.id))
            return [{"path": p, "chunk_ids": sections[p]} for p in order]

    async def add_document_chunks(self, chunks: list[dict[str, Any]]) -> None:
        async with await self._session() as session:
            for chunk in chunks:
                session.add(
                    m.DocumentChunk(
                        id=uuid.UUID(chunk["chunk_id"]),
                        doc_id=uuid.UUID(chunk["doc_id"]),
                        chunk_role=chunk.get("chunk_role", "CHILD"),
                        section_path=chunk.get("section_path"),
                        page_number=chunk.get("page_number"),
                        bbox=chunk.get("bbox"),
                        element_type=chunk.get("element_type", "text"),
                        raw_text=chunk.get("raw_text", ""),
                        contextual_header=chunk.get("contextual_header"),
                        token_count=chunk.get("token_count"),
                        qdrant_point_id=chunk.get("qdrant_point_id"),
                    )
                )
            await session.commit()

    async def get_chunk_texts(self, chunk_ids: list[str]) -> dict[str, str]:
        if not chunk_ids:
            return {}
        ids = [uuid.UUID(c) for c in chunk_ids]
        async with await self._session() as session:
            result = await session.execute(
                select(m.DocumentChunk).where(m.DocumentChunk.id.in_(ids))
            )
            return {str(c.id): c.raw_text for c in result.scalars()}
