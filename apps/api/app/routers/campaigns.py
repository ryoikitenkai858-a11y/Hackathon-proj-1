"""Campaigns & skill-tree routes (spec §10)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.agents.planner_agent import create_campaign
from app.deps import get_llm, get_repository

router = APIRouter(prefix="/api/v1", tags=["campaigns"])

DEFAULT_EMAIL = "learner@vidhyaquest.dev"


def resolve_user(repo, email: str | None):
    import asyncio

    return asyncio.ensure_future(
        repo.get_or_create_user(
            email or DEFAULT_EMAIL, display_name=(email or DEFAULT_EMAIL).split("@")[0]
        )
    )


class CreateCampaignBody(BaseModel):
    goal_text: str = Field(min_length=3, max_length=2000)
    doc_id: str | None = None
    native_lang: str = "ta"
    target_days: int = Field(default=14, ge=1, le=365)
    starting_code_mix_pct: int = Field(default=70, ge=0, le=90)
    title: str | None = None


@router.post("/campaigns", status_code=201)
async def post_campaign(
    body: CreateCampaignBody,
    x_user_email: str | None = Header(default=None),
    repo=Depends(get_repository),
    llm=Depends(get_llm),
):
    user = await resolve_user(repo, x_user_email)
    plan = await create_campaign(
        repo,
        user_id=user.id,
        goal_text=body.goal_text,
        doc_id=body.doc_id,
        native_lang=body.native_lang,
        target_days=body.target_days,
        starting_code_mix_pct=body.starting_code_mix_pct,
        title=body.title,
        llm=llm,
    )
    return {
        "campaign": _campaign_dict(plan.campaign),
        "nodes": [_node_dict(n) for n in plan.nodes],
        "edges": [_edge_dict(e) for e in plan.edges],
        "builder": plan.builder,
    }


@router.get("/campaigns")
async def list_campaigns(
    x_user_email: str | None = Header(default=None),
    repo=Depends(get_repository),
):
    user = await resolve_user(repo, x_user_email)
    campaigns = await repo.list_campaigns(user.id)
    return {"campaigns": [_campaign_dict(c) for c in campaigns]}


@router.get("/campaigns/{campaign_id}/graph")
async def get_graph(
    campaign_id: str,
    x_user_email: str | None = Header(default=None),
    repo=Depends(get_repository),
):
    campaign = await repo.get_campaign(campaign_id)
    if campaign is None:
        raise HTTPException(404, "campaign not found")
    user = await resolve_user(repo, x_user_email)
    nodes = await repo.list_nodes(campaign_id)
    edges = await repo.list_edges(campaign_id)

    node_views: list[dict[str, Any]] = []
    for node in nodes:
        state = await repo.get_learner_state(user.id, node.id)
        node_views.append(
            {
                **_node_dict(node),
                "learner": {
                    "status": state.status if state else "LOCKED",
                    "bkt_mastery": state.bkt_mastery if state else 0.25,
                    "fsrs_shield_hp": state.fsrs_shield_hp if state else 100,
                    "current_modality": state.current_modality if state else "TEXT",
                    "current_code_mix_pct": state.current_code_mix_pct
                    if state
                    else 70,
                }
                if state
                else None,
            }
        )
    return {
        "campaign": _campaign_dict(campaign),
        "nodes": node_views,
        "edges": [_edge_dict(e) for e in edges],
    }


@router.get("/campaigns/{campaign_id}/adaptation-logs")
async def adaptation_logs(campaign_id: str, repo=Depends(get_repository)):
    campaign = await repo.get_campaign(campaign_id)
    if campaign is None:
        raise HTTPException(404, "campaign not found")
    logs = await repo.list_adaptation_logs(campaign_id)
    return {
        "logs": [
            {
                "id": log.id,
                "created_at": log.created_at.isoformat() if log.created_at else None,
                "diagnosis_tags": log.diagnosis_tags,
                "bkt_before": log.bkt_before,
                "bkt_after": log.bkt_after,
                "slip_before": log.slip_before,
                "slip_after": log.slip_after,
                "fsrs_next_review_hours": log.fsrs_next_review_hours,
                "actions_taken": log.actions_taken,
            }
            for log in logs
        ]
    }


@router.get("/campaigns/{campaign_id}/offline-pack")
async def offline_pack(
    campaign_id: str,
    x_user_email: str | None = Header(default=None),
    repo=Depends(get_repository),
):
    """Everything the PWA needs to replay this campaign with no network
    (spec §11.5): graph + learner states + pre-generated quests."""
    campaign = await repo.get_campaign(campaign_id)
    if campaign is None:
        raise HTTPException(404, "campaign not found")
    user = await resolve_user(repo, x_user_email)
    nodes = await repo.list_nodes(campaign_id)
    edges = await repo.list_edges(campaign_id)
    quests = await repo.list_quests(campaign_id)

    node_views: list[dict[str, Any]] = []
    for node in nodes:
        state = await repo.get_learner_state(user.id, node.id)
        node_views.append(
            {
                **_node_dict(node),
                "learner": {
                    "status": state.status if state else "LOCKED",
                    "bkt_mastery": state.bkt_mastery if state else 0.25,
                    "fsrs_shield_hp": state.fsrs_shield_hp if state else 100,
                    "current_modality": state.current_modality if state else "TEXT",
                    "current_code_mix_pct": state.current_code_mix_pct
                    if state
                    else 70,
                }
                if state
                else None,
            }
        )

    return {
        "campaign": _campaign_dict(campaign),
        "nodes": node_views,
        "edges": [_edge_dict(e) for e in edges],
        "quests": [
            {
                "id": q.id,
                "node_id": q.node_id,
                "payload": q.payload,
                "crag_verdict": q.crag_verdict,
                "grounding_score": q.grounding_score,
                "sympy_verified": q.sympy_verified,
                "sympy_script": q.sympy_script,
            }
            for q in quests
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _campaign_dict(c) -> dict[str, Any]:
    return {
        "id": c.id,
        "user_id": c.user_id,
        "title": c.title,
        "goal_text": c.goal_text,
        "doc_id": c.doc_id,
        "target_days": c.target_days,
        "native_lang": c.native_lang,
        "status": c.status,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def _node_dict(n) -> dict[str, Any]:
    return {
        "id": n.id,
        "campaign_id": n.campaign_id,
        "slug": n.slug,
        "title_en": n.title_en,
        "title_native": n.title_native,
        "node_type": n.node_type,
        "tier_level": n.tier_level,
        "position_x": n.position_x,
        "position_y": n.position_y,
        "bloom_level": n.bloom_level,
        "estimated_minutes": n.estimated_minutes,
        "source_refs": n.source_refs,
        "spawned_by_log_id": n.spawned_by_log_id,
    }


def _edge_dict(e) -> dict[str, Any]:
    return {
        "id": e.id,
        "source": e.source_node_id,
        "target": e.target_node_id,
        "edge_type": e.edge_type,
    }
