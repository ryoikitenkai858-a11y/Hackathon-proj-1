"""In-memory Repository — same semantics as PostgresRepository, used in tests
and explicitly-opted local dev (REPOSITORY=memory). Never a silent fallback
on the live path."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from app.repositories import (
    AdaptationLogRecord,
    BossSessionRecord,
    CampaignRecord,
    EdgeRecord,
    LearnerStateRecord,
    NodeRecord,
    QuestRecord,
    Repository,
    TelemetryRecord,
    UserRecord,
)


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class InMemoryRepository:
    def __init__(self) -> None:
        self.users: dict[str, UserRecord] = {}
        self.users_by_email: dict[str, str] = {}
        self.campaigns: dict[str, CampaignRecord] = {}
        self.nodes: dict[str, NodeRecord] = {}
        self.edges: dict[str, EdgeRecord] = {}
        self.learner_states: dict[tuple[str, str], LearnerStateRecord] = {}
        self.quests: dict[str, QuestRecord] = {}
        self.telemetry: list[TelemetryRecord] = []
        self.adaptation_logs: list[AdaptationLogRecord] = []
        self.boss_sessions: dict[str, BossSessionRecord] = {}
        self.chunk_sections: dict[str, list[dict[str, Any]]] = {}
        self.document_chunks: list[dict[str, Any]] = []

    # ---- users -----------------------------------------------------------
    async def get_or_create_user(self, email: str, **kwargs: Any) -> UserRecord:
        uid = self.users_by_email.get(email)
        if uid:
            return self.users[uid]
        user = UserRecord(id=_uuid(), email=email, **kwargs)
        self.users[user.id] = user
        self.users_by_email[email] = user.id
        return user

    # ---- campaigns / graph ----------------------------------------------
    async def create_campaign(self, record: CampaignRecord) -> CampaignRecord:
        record.created_at = record.created_at or _now()
        self.campaigns[record.id] = record
        return record

    async def get_campaign(self, campaign_id: str) -> CampaignRecord | None:
        return self.campaigns.get(campaign_id)

    async def list_campaigns(self, user_id: str) -> list[CampaignRecord]:
        return [c for c in self.campaigns.values() if c.user_id == user_id]

    async def add_node(self, record: NodeRecord) -> NodeRecord:
        self.nodes[record.id] = record
        return record

    async def get_node(self, node_id: str) -> NodeRecord | None:
        return self.nodes.get(node_id)

    async def list_nodes(self, campaign_id: str) -> list[NodeRecord]:
        return [n for n in self.nodes.values() if n.campaign_id == campaign_id]

    async def add_edge(self, record: EdgeRecord) -> EdgeRecord:
        self.edges[record.id] = record
        return record

    async def list_edges(self, campaign_id: str) -> list[EdgeRecord]:
        return [e for e in self.edges.values() if e.campaign_id == campaign_id]

    # ---- learner state ---------------------------------------------------
    async def get_learner_state(
        self, user_id: str, node_id: str
    ) -> LearnerStateRecord | None:
        return self.learner_states.get((user_id, node_id))

    async def save_learner_state(self, record: LearnerStateRecord) -> None:
        record.updated_at = _now()
        self.learner_states[(record.user_id, record.node_id)] = record

    # ---- quests / telemetry / logs ---------------------------------------
    async def save_quest(self, record: QuestRecord) -> QuestRecord:
        record.created_at = record.created_at or _now()
        self.quests[record.id] = record
        return record

    async def get_quest(self, quest_id: str) -> QuestRecord | None:
        return self.quests.get(quest_id)

    async def list_learner_states(
        self, user_id: str, campaign_id: str | None = None
    ) -> list[LearnerStateRecord]:
        out: list[LearnerStateRecord] = []
        for (uid, node_id), rec in self.learner_states.items():
            if uid != user_id:
                continue
            if campaign_id is not None:
                node = self.nodes.get(node_id)
                if node is None or node.campaign_id != campaign_id:
                    continue
            out.append(rec)
        return out

    async def list_quests(self, campaign_id: str) -> list[QuestRecord]:
        node_ids = {
            n.id for n in self.nodes.values() if n.campaign_id == campaign_id
        }
        return [q for q in self.quests.values() if q.node_id in node_ids]

    async def add_telemetry(self, record: TelemetryRecord) -> TelemetryRecord:
        record.created_at = record.created_at or _now()
        self.telemetry.append(record)
        return record

    async def recent_telemetry(
        self, user_id: str, node_id: str, limit: int = 10
    ) -> list[TelemetryRecord]:
        matching = [
            t
            for t in self.telemetry
            if t.user_id == user_id and t.node_id == node_id
        ]
        return matching[-limit:]

    async def add_adaptation_log(self, record: AdaptationLogRecord) -> None:
        record.created_at = record.created_at or _now()
        self.adaptation_logs.append(record)

    async def list_adaptation_logs(
        self, campaign_id: str, limit: int = 100
    ) -> list[AdaptationLogRecord]:
        matching = [
            log for log in self.adaptation_logs if log.campaign_id == campaign_id
        ]
        return matching[-limit:]

    # ---- boss ------------------------------------------------------------
    async def save_boss_session(self, record: BossSessionRecord) -> BossSessionRecord:
        self.boss_sessions[record.id] = record
        return record

    async def get_boss_session(self, session_id: str) -> BossSessionRecord | None:
        return self.boss_sessions.get(session_id)

    # ---- documents -------------------------------------------------------
    async def list_chunk_sections(self, doc_id: str) -> list[dict[str, Any]]:
        sections: dict[str, list[str]] = {}
        order: list[str] = []
        for chunk in self.document_chunks:
            if chunk.get("doc_id") != doc_id:
                continue
            path = chunk.get("section_path") or "introduction"
            if path not in sections:
                sections[path] = []
                order.append(path)
            sections[path].append(chunk.get("chunk_id", ""))
        return [{"path": p, "chunk_ids": sections[p]} for p in order]

    async def add_document_chunks(self, chunks: list[dict[str, Any]]) -> None:
        self.document_chunks.extend(chunks)

    async def get_chunk_texts(self, chunk_ids: list[str]) -> dict[str, str]:
        wanted = set(chunk_ids)
        return {
            c.get("chunk_id", ""): c.get("raw_text", "")
            for c in self.document_chunks
            if c.get("chunk_id") in wanted
        }


def build_repository() -> Repository:
    """Factory — REPOSITORY env selects the implementation (default: postgres)."""
    import os

    if os.environ.get("REPOSITORY", "postgres").lower() == "memory":
        return InMemoryRepository()
    from app.repositories.postgres import PostgresRepository

    return PostgresRepository()
