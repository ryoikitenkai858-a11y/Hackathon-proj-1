"""Curriculum Planner Agent — goal / PDF → playable Skill-Tree Campaign (spec §2, §10).

Real code paths only:
  * document-backed campaigns → sections from the repository's indexed chunks
    (LLM refines the DAG when available; deterministic section-DAG otherwise)
  * custom-goal campaigns    → TIER_HEAVY builds the concept DAG
  * no LLM, no document      → honest minimal single-node starter campaign
    flagged `builder: "fallback_single_node"` (never a fake full curriculum).
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from typing import Any

from app.agents.llm_router import TIER_HEAVY, span
from app.rag.graph_builder import build_dag_from_llm, build_dag_from_sections
from app.repositories import (
    CampaignRecord,
    EdgeRecord,
    LearnerStateRecord,
    NodeRecord,
)

logger = logging.getLogger(__name__)


@dataclass
class CampaignPlan:
    campaign: CampaignRecord
    nodes: list[NodeRecord]
    edges: list[EdgeRecord]
    builder: str


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80] or "concept"


async def create_campaign(
    repo,
    *,
    user_id: str,
    goal_text: str,
    doc_id: str | None = None,
    native_lang: str = "ta",
    target_days: int = 14,
    starting_code_mix_pct: int = 70,
    title: str | None = None,
    llm=None,
) -> CampaignPlan:
    campaign = CampaignRecord(
        id=str(uuid.uuid4()),
        user_id=user_id,
        title=title or goal_text[:80] or "Learning campaign",
        goal_text=goal_text,
        doc_id=doc_id,
        target_days=target_days,
        native_lang=native_lang,
    )
    await repo.create_campaign(campaign)

    sections = await repo.list_chunk_sections(doc_id) if doc_id else []
    graph = None
    builder = "deterministic_sections"

    if sections:
        if llm is not None and llm.available:
            try:
                async with span("planner_llm_dag", sections=len(sections)):
                    payload = await llm.complete_json(
                        "Build a prerequisite concept DAG for this chapter. "
                        'Return JSON {"concepts": [{"id", "title", "prereqs", '
                        '"bloom", "confidence"}], "chunk_map": {}} where ids '
                        "reference these section paths:\n"
                        + "\n".join(s["path"] for s in sections),
                        tier=TIER_HEAVY,
                    )
                if payload.get("concepts"):
                    graph = build_dag_from_llm(payload, chapter_title=campaign.title)
                    builder = "llm_dag"
            except Exception as exc:
                logger.warning("LLM planner failed, using section DAG: %s", exc)
        if graph is None:
            graph = build_dag_from_sections(
                sections, chapter_title=campaign.title
            )
    elif llm is not None and llm.available:
        try:
            async with span("planner_llm_goal"):
                payload = await llm.complete_json(
                    "Break this learning goal into 4-8 prerequisite-ordered "
                    "atomic concepts (beginner to advanced). "
                    'Return JSON {"concepts": [{"id", "title", "prereqs", '
                    '"bloom"}]}.\n'
                    f"GOAL: {goal_text}",
                    tier=TIER_HEAVY,
                )
            graph = build_dag_from_llm(payload, chapter_title=campaign.title)
            builder = "llm_goal_dag"
        except Exception as exc:
            logger.warning("LLM goal planning failed: %s", exc)

    if graph is None:
        # honest minimal starter — clearly flagged, no fake curriculum
        core_id = str(uuid.uuid4())
        boss_id = str(uuid.uuid4())
        nodes = [
            NodeRecord(
                id=core_id,
                campaign_id=campaign.id,
                slug=_slugify(goal_text or "start"),
                title_en=goal_text[:120] or "Start here",
                node_type="CORE",
                tier_level=0,
                bloom_level="Understand",
            ),
            NodeRecord(
                id=boss_id,
                campaign_id=campaign.id,
                slug="boss",
                title_en="Feynman Voice Boss Fight",
                node_type="BOSS",
                tier_level=1,
                bloom_level="Create",
            ),
        ]
        edges = [
            EdgeRecord(
                id=str(uuid.uuid4()),
                campaign_id=campaign.id,
                source_node_id=core_id,
                target_node_id=boss_id,
                edge_type="BOSS_GATE",
            )
        ]
        builder = "fallback_single_node"
    else:
        nodes = [
            NodeRecord(
                id=n.id,
                campaign_id=campaign.id,
                slug=n.slug,
                title_en=n.title_en,
                title_native=n.title_native,
                description_simple=n.description_simple,
                node_type=n.node_type,
                tier_level=n.tier_level,
                position_x=n.position_x,
                position_y=n.position_y,
                bloom_level=n.bloom_level,
                estimated_minutes=n.estimated_minutes,
                source_refs=n.source_refs,
                diagram_id=n.diagram_id,
            )
            for n in graph.nodes.values()
        ]
        edges = [
            EdgeRecord(
                id=str(uuid.uuid4()),
                campaign_id=campaign.id,
                source_node_id=e.source,
                target_node_id=e.target,
                edge_type=e.edge_type,
            )
            for e in graph.edges
        ]

    for node in nodes:
        await repo.add_node(node)
    for edge in edges:
        await repo.add_edge(edge)

    # learner states: tier 0 unlocked, everything else locked
    for node in nodes:
        await repo.save_learner_state(
            LearnerStateRecord(
                id=str(uuid.uuid4()),
                user_id=user_id,
                node_id=node.id,
                status="UNLOCKED"
                if (node.tier_level == 0 and node.node_type != "BOSS")
                else "LOCKED",
                current_code_mix_pct=starting_code_mix_pct,
            )
        )

    logger.info(
        "campaign %s created: %d nodes, %d edges (builder=%s)",
        campaign.id,
        len(nodes),
        len(edges),
        builder,
    )
    return CampaignPlan(
        campaign=campaign, nodes=nodes, edges=edges, builder=builder
    )
