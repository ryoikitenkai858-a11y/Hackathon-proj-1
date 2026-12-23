"""ARQ async worker — heavy PDF ingestion off the request path (spec §4).

Run: arq app.workers.arq_worker.WorkerSettings   (docker-compose `worker`)
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from arq import cron
from arq.connections import RedisSettings

from app.config import settings

logger = logging.getLogger("worker")


async def ingest_pdf_task(ctx: dict[str, Any], *, pdf_path: str, title: str,
                          subject: str = "Science", chapter: str = "",
                          doc_id: str | None = None) -> dict[str, Any]:
    """Parse → chunk → header → index a PDF (Stage A pipeline)."""
    from app.rag.embeddings import get_embedder
    from app.rag.ingestion import ingest_pdf
    from app.rag.vector_store import QdrantVectorStore

    path = Path(pdf_path)
    if not path.exists():
        return {"status": "FAILED", "error": f"not found: {pdf_path}"}

    result = await ingest_pdf(
        path,
        embedder=get_embedder(),
        store=QdrantVectorStore(),
        title=title,
        subject=subject,
        chapter=chapter,
        doc_id=doc_id,
    )
    logger.info("ingested %s: %s", pdf_path, result.stats)
    return {"status": "INDEXED", **result.stats}


async def on_startup(ctx: dict[str, Any]) -> None:
    Path(settings.storage_dir).mkdir(parents=True, exist_ok=True)
    logger.info("vidyaquest worker started (storage=%s)", settings.storage_dir)


async def ping(_ctx: dict[str, Any]) -> str:
    return "pong"


class WorkerSettings:
    functions = [ingest_pdf_task, ping]
    on_startup = on_startup
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    # daily FSRS decay re-index hook placeholder
    cron_jobs = [cron(ping, hour=3, minute=0)]
