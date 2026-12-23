"""Persistence layer — repository protocol + record types.

Live path uses `PostgresRepository` (SQLAlchemy async, spec §8.1 tables).
Tests inject `InMemoryRepository` through FastAPI dependency overrides so the
SAME service/policy code runs against both (no fake data on the live path).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol, runtime_checkable


def _uuid() -> str:
    return str(uuid.uuid4())


@dataclass
class CampaignRecord:
    id: str
    user_id: str
    title: str
    goal_text: str
    doc_id: str | None = None
    target_days: int = 14
    native_lang: str = "ta"
    status: str = "ACTIVE"
    created_at: datetime | None = None


@dataclass
class NodeRecord:
    id: str
    campaign_id: str
    slug: str
    title_en: str
    title_native: str = ""
    description_simple: str = ""
    node_type: str = "CORE"  # CORE | SIDE_QUEST | BOSS
    tier_level: int = 0
    position_x: float = 0.0
    position_y: float = 0.0
    bloom_level: str = "Understand"
    estimated_minutes: int = 3
    source_refs: list[str] = field(default_factory=list)
    diagram_id: str | None = None
    spawned_by_log_id: str | None = None


@dataclass
class EdgeRecord:
    id: str
    campaign_id: str
    source_node_id: str
    target_node_id: str
    edge_type: str = "PREREQ"


@dataclass
class LearnerStateRecord:
    id: str
    user_id: str
    node_id: str
    status: str = "UNLOCKED"
    bkt_mastery: float = 0.25
    bkt_slip_eff: float = 0.10
    fsrs_state: dict[str, Any] | None = None
    fsrs_due_at: datetime | None = None
    fsrs_shield_hp: int = 100
    attempts_count: int = 0
    consecutive_correct: int = 0
    consecutive_wrong: int = 0
    current_modality: str = "TEXT"
    current_code_mix_pct: int = 70
    updated_at: datetime | None = None


@dataclass
class QuestRecord:
    id: str
    user_id: str
    node_id: str
    payload: dict[str, Any]
    audio_path: str | None = None
    crag_verdict: str = "CORRECT"
    grounding_score: float = 0.0
    sympy_verified: bool = False
    sympy_script: str | None = None
    generation_latency_ms: int = 0
    llm_cost_usd: float = 0.0
    created_at: datetime | None = None


@dataclass
class TelemetryRecord:
    id: str
    user_id: str
    campaign_id: str | None
    node_id: str | None
    quest_id: str | None
    is_correct: bool
    selected_option_id: str | None = None
    misconception_tag: str | None = None
    response_time_ms: int = 0
    dwell_time_ms: int = 0
    expected_time_ms: int = 0
    translate_tap_count: int = 0
    translated_terms: list[str] = field(default_factory=list)
    audio_replay_count: int = 0
    hint_level_used: int = 0
    modality_shown: str = "TEXT"
    code_mix_native_pct: int = 70
    created_at: datetime | None = None


@dataclass
class AdaptationLogRecord:
    id: str
    user_id: str
    campaign_id: str | None
    node_id: str | None
    telemetry_event_id: str | None
    diagnosis_tags: list[dict[str, Any]]
    bkt_before: float | None
    bkt_after: float | None
    slip_before: float | None
    slip_after: float | None
    fsrs_next_review_hours: float | None
    actions_taken: list[dict[str, Any]]
    created_at: datetime | None = None


@dataclass
class BossSessionRecord:
    id: str
    user_id: str
    node_id: str
    boss_hp: int = 100
    round_num: int = 1
    checklist: list[dict[str, Any]] = field(default_factory=list)
    turns: list[dict[str, Any]] = field(default_factory=list)
    status: str = "IN_PROGRESS"


@dataclass
class UserRecord:
    id: str
    email: str
    display_name: str = ""
    native_lang: str = "ta"
    target_lang: str = "en"
    code_mix_native_pct: int = 70
    preferred_modality: str = "TEXT"
    chunk_level: str = "STANDARD"
    baseline_wpm: int = 140
    accessibility_prefs: dict[str, Any] = field(default_factory=dict)
    xp_total: int = 0
    streak_days: int = 0
    level: int = 1


@runtime_checkable
class Repository(Protocol):
    """Async persistence used by routers + quest graph."""

    # users
    async def get_or_create_user(self, email: str, **kwargs: Any) -> UserRecord: ...

    # campaigns / graph
    async def create_campaign(self, record: CampaignRecord) -> CampaignRecord: ...
    async def get_campaign(self, campaign_id: str) -> CampaignRecord | None: ...
    async def list_campaigns(self, user_id: str) -> list[CampaignRecord]: ...
    async def add_node(self, record: NodeRecord) -> NodeRecord: ...
    async def get_node(self, node_id: str) -> NodeRecord | None: ...
    async def list_nodes(self, campaign_id: str) -> list[NodeRecord]: ...
    async def add_edge(self, record: EdgeRecord) -> EdgeRecord: ...
    async def list_edges(self, campaign_id: str) -> list[EdgeRecord]: ...

    # learner state
    async def get_learner_state(
        self, user_id: str, node_id: str
    ) -> LearnerStateRecord | None: ...
    async def save_learner_state(self, record: LearnerStateRecord) -> None: ...

    # quests / telemetry / logs
    async def save_quest(self, record: QuestRecord) -> QuestRecord: ...
    async def get_quest(self, quest_id: str) -> QuestRecord | None: ...
    async def add_telemetry(self, record: TelemetryRecord) -> TelemetryRecord: ...
    async def recent_telemetry(
        self, user_id: str, node_id: str, limit: int = 10
    ) -> list[TelemetryRecord]: ...
    async def add_adaptation_log(self, record: AdaptationLogRecord) -> None: ...
    async def list_adaptation_logs(
        self, campaign_id: str, limit: int = 100
    ) -> list[AdaptationLogRecord]: ...

    # boss
    async def save_boss_session(self, record: BossSessionRecord) -> BossSessionRecord: ...
    async def get_boss_session(self, session_id: str) -> BossSessionRecord | None: ...

    # document chunks (planner reads sections from here)
    async def list_chunk_sections(self, doc_id: str) -> list[dict[str, Any]]: ...
    async def add_document_chunks(self, chunks: list[dict[str, Any]]) -> None: ...
    async def get_chunk_texts(self, chunk_ids: list[str]) -> dict[str, str]: ...

    async def list_learner_states(
        self, user_id: str, campaign_id: str | None = None
    ) -> list[LearnerStateRecord]: ...

    async def list_quests(self, campaign_id: str) -> list[QuestRecord]: ...
