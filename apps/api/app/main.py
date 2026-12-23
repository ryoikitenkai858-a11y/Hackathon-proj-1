"""VidyaQuest API entrypoint — FastAPI + LangGraph orchestrator (spec §3, §10).

Phase 1 ships the app skeleton, config, DB models and /health.
Routers (documents, campaigns, quests, boss, voice, diagrams, users, metrics)
are wired in Phases 2–4.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db.session import dispose_engine
from app.health import collect_health
from app.routers import boss, campaigns, demo, quests, voice


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    yield
    await dispose_engine()


app = FastAPI(
    title="VidyaQuest API",
    description=(
        "Offline-capable, multimodal, self-correcting RPG learning system "
        "powered by Verified Graph-CRAG (GHCI 27 — PS2 Accessible Learning)."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(campaigns.router)
app.include_router(quests.router)
app.include_router(boss.router)
app.include_router(voice.router)
app.include_router(demo.router)


@app.get("/health")
async def health() -> dict:
    """Liveness + dependency checks for Postgres, Qdrant and Redis."""
    return await collect_health()


@app.get("/api/v1/health")
async def api_health() -> dict:
    return await collect_health()


@app.get("/")
async def root() -> dict:
    return {
        "app": settings.app_name,
        "docs": "/docs",
        "health": "/health",
        "status": "scaffold-ready",
    }
