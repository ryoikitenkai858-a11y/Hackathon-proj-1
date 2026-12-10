"""SQLAlchemy 2.0 async models — VidyaQuest PostgreSQL schema (spec §8.1).

All tables from the master spec: users, documents, document_chunks, diagrams,
campaigns, concept_nodes, concept_edges, learner_node_states, quests,
telemetry_events, adaptation_logs, user_vocab_loot, boss_sessions,
verification_metrics.

Status/enum-ish columns are stored as String with documented value sets to keep
Alembic migrations simple and portable.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Base(DeclarativeBase):
    """Declarative base for all VidyaQuest tables."""


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ---------------------------------------------------------------------------
# 8.1 Tables
# ---------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    # native_lang e.g. 'ta', target_lang 'en'
    # preferred_modality: TEXT | VOICE_ANALOGY | VISUAL_DIAGRAM | INTERACTIVE_STEP
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(255))
    native_lang: Mapped[str] = mapped_column(String(16), default="ta", nullable=False)
    target_lang: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    code_mix_native_pct: Mapped[int] = mapped_column(Integer, default=70, nullable=False)
    preferred_modality: Mapped[str] = mapped_column(String(32), default="TEXT", nullable=False)
    # chunk_level: 'STANDARD' | 'MICRO'
    chunk_level: Mapped[str] = mapped_column(String(16), default="STANDARD", nullable=False)
    baseline_wpm: Mapped[int] = mapped_column(Integer, default=140, nullable=False)
    accessibility_prefs: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, nullable=False
    )
    xp_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    streak_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    level: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    documents: Mapped[list["Document"]] = relationship(back_populates="owner")


class Document(Base):
    __tablename__ = "documents"

    # source_type: 'NCERT' | 'NPTEL' | 'USER_PDF' | 'WEB_PACK'
    # parse_status: 'QUEUED' | 'PARSING' | 'INDEXED' | 'FAILED'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(255))
    chapter: Mapped[str | None] = mapped_column(String(255))
    source_type: Mapped[str] = mapped_column(String(32), default="USER_PDF", nullable=False)
    file_path: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    parse_status: Mapped[str] = mapped_column(String(16), default="QUEUED", nullable=False)
    parse_stats: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    owner: Mapped[User | None] = relationship(back_populates="documents")
    chunks: Mapped[list["DocumentChunk"]] = relationship(back_populates="document")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    # chunk_role: 'PARENT' | 'CHILD'
    # element_type: 'text' | 'table' | 'equation' | 'figure' | 'example'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    doc_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_chunks.id", ondelete="CASCADE")
    )
    chunk_role: Mapped[str] = mapped_column(String(16), nullable=False)
    section_path: Mapped[str | None] = mapped_column(Text)
    page_number: Mapped[int | None] = mapped_column(Integer)
    bbox: Mapped[list[Any] | None] = mapped_column(JSONB)  # [x1, y1, x2, y2] normalized 0..1
    element_type: Mapped[str] = mapped_column(String(16), default="text", nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    contextual_header: Mapped[str | None] = mapped_column(Text)
    concept_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    token_count: Mapped[int | None] = mapped_column(Integer)
    qdrant_point_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    document: Mapped[Document] = relationship(back_populates="chunks")


class Diagram(Base):
    __tablename__ = "diagrams"

    # diagram_type: GRAPH_2D | CIRCUIT | FLOWCHART | LABELED_ANATOMY | GEOMETRY | TABLE_VISUAL
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    doc_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    page_number: Mapped[int | None] = mapped_column(Integer)
    bbox: Mapped[list[Any] | None] = mapped_column(JSONB)
    image_path: Mapped[str | None] = mapped_column(Text)
    diagram_type: Mapped[str] = mapped_column(String(32), nullable=False)
    technical_caption: Mapped[str | None] = mapped_column(Text)
    spatial_graph: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Campaign(Base):
    __tablename__ = "campaigns"

    # status: 'ACTIVE' | 'COMPLETED'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    goal_text: Mapped[str] = mapped_column(Text, nullable=False)
    doc_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL")
    )
    target_days: Mapped[int] = mapped_column(Integer, default=14, nullable=False)
    native_lang: Mapped[str] = mapped_column(String(16), default="ta", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    concept_nodes: Mapped[list["ConceptNode"]] = relationship(back_populates="campaign")


class ConceptNode(Base):
    __tablename__ = "concept_nodes"

    # node_type: 'CORE' | 'SIDE_QUEST' | 'BOSS'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False
    )
    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    title_en: Mapped[str] = mapped_column(String(512), nullable=False)
    title_native: Mapped[str | None] = mapped_column(String(512))
    description_simple: Mapped[str | None] = mapped_column(Text)
    node_type: Mapped[str] = mapped_column(String(16), default="CORE", nullable=False)
    tier_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    position_x: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    position_y: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    bloom_level: Mapped[str] = mapped_column(String(32), default="Understand", nullable=False)
    estimated_minutes: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    source_refs: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    diagram_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("diagrams.id", ondelete="SET NULL")
    )
    spawned_by_log_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    campaign: Mapped[Campaign] = relationship(back_populates="concept_nodes")


class ConceptEdge(Base):
    __tablename__ = "concept_edges"

    # edge_type: 'PREREQ' | 'REMEDIAL_INJECT' | 'BOSS_GATE'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False
    )
    source_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("concept_nodes.id", ondelete="CASCADE"), nullable=False
    )
    target_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("concept_nodes.id", ondelete="CASCADE"), nullable=False
    )
    edge_type: Mapped[str] = mapped_column(String(24), default="PREREQ", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LearnerNodeState(Base):
    __tablename__ = "learner_node_states"

    # status: 'LOCKED' | 'UNLOCKED' | 'STRUGGLING' | 'MASTERED' | 'DECAYING'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("concept_nodes.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), default="UNLOCKED", nullable=False)
    bkt_mastery: Mapped[float] = mapped_column(Float, default=0.25, nullable=False)
    bkt_slip_eff: Mapped[float] = mapped_column(Float, default=0.10, nullable=False)
    fsrs_state: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    fsrs_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fsrs_shield_hp: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    attempts_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consecutive_correct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consecutive_wrong: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_modality: Mapped[str] = mapped_column(String(32), default="TEXT", nullable=False)
    current_code_mix_pct: Mapped[int] = mapped_column(Integer, default=70, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Quest(Base):
    __tablename__ = "quests"

    # crag_verdict: 'CORRECT' | 'AMBIGUOUS' | 'INCORRECT'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("concept_nodes.id", ondelete="CASCADE"), nullable=False
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)  # VerifiedQuestCard
    audio_path: Mapped[str | None] = mapped_column(Text)
    crag_verdict: Mapped[str] = mapped_column(String(16), nullable=False)
    grounding_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    sympy_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sympy_script: Mapped[str | None] = mapped_column(Text)
    generation_latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    llm_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TelemetryEvent(Base):
    __tablename__ = "telemetry_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="SET NULL")
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("concept_nodes.id", ondelete="SET NULL")
    )
    quest_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quests.id", ondelete="SET NULL")
    )
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    selected_option_id: Mapped[str | None] = mapped_column(String(8))
    misconception_tag: Mapped[str | None] = mapped_column(String(64))
    response_time_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dwell_time_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expected_time_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    translate_tap_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    translated_terms: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    audio_replay_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    hint_level_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    modality_shown: Mapped[str] = mapped_column(String(32), default="TEXT", nullable=False)
    code_mix_native_pct: Mapped[int] = mapped_column(Integer, default=70, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AdaptationLog(Base):
    __tablename__ = "adaptation_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="SET NULL")
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("concept_nodes.id", ondelete="SET NULL")
    )
    telemetry_event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("telemetry_events.id", ondelete="SET NULL")
    )
    diagnosis_tags: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    bkt_before: Mapped[float | None] = mapped_column(Float)
    bkt_after: Mapped[float | None] = mapped_column(Float)
    slip_before: Mapped[float | None] = mapped_column(Float)
    slip_after: Mapped[float | None] = mapped_column(Float)
    fsrs_next_review_hours: Mapped[float | None] = mapped_column(Float)
    actions_taken: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class UserVocabLoot(Base):
    __tablename__ = "user_vocab_loot"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    term_en: Mapped[str] = mapped_column(String(255), nullable=False)
    term_native: Mapped[str | None] = mapped_column(String(255))
    simple_meaning: Mapped[str | None] = mapped_column(Text)
    tap_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    mastered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source_node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("concept_nodes.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class BossSession(Base):
    __tablename__ = "boss_sessions"

    # status: 'IN_PROGRESS' | 'VICTORY' | 'RETRY'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("concept_nodes.id", ondelete="CASCADE"), nullable=False
    )
    boss_hp: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    round_num: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    checklist: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    turns: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="IN_PROGRESS", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class VerificationMetric(Base):
    __tablename__ = "verification_metrics"

    # gate_name: 'GROUNDING' | 'SYMPY' | 'PARITY'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    quest_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quests.id", ondelete="SET NULL")
    )
    gate_name: Mapped[str] = mapped_column(String(16), nullable=False)
    initial_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    retries_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    final_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error_summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
