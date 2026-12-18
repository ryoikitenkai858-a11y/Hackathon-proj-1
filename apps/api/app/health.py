"""Health checks for Postgres, Qdrant and Redis (spec Phase 1 acceptance).

Each check degrades gracefully: if the client library or the service is
unavailable, the check returns ok=false with a clear detail string instead of
raising, so /health always reports all three components.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from app.config import settings


async def check_postgres(timeout: float = 2.0) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        engine = create_async_engine(settings.database_url, poolclass=None)
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        finally:
            await engine.dispose()
        return {"ok": True, "latency_ms": round((time.perf_counter() - start) * 1000, 1)}
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            "detail": f"{type(exc).__name__}: {exc}"[:300],
        }


async def check_qdrant(timeout: float = 2.0) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        import httpx

        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(
                f"{settings.qdrant_url.rstrip('/')}/collections",
                headers=settings.qdrant_headers,
            )
            resp.raise_for_status()
        return {"ok": True, "latency_ms": round((time.perf_counter() - start) * 1000, 1)}
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            "detail": f"{type(exc).__name__}: {exc}"[:300],
        }


async def check_redis(timeout: float = 2.0) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.redis_url, socket_connect_timeout=timeout)
        try:
            await client.ping()
        finally:
            await client.aclose()
        return {"ok": True, "latency_ms": round((time.perf_counter() - start) * 1000, 1)}
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            "detail": f"{type(exc).__name__}: {exc}"[:300],
        }


async def collect_health() -> dict[str, Any]:
    postgres, qdrant, redis = await asyncio.gather(
        check_postgres(), check_qdrant(), check_redis()
    )
    checks = {"postgres": postgres, "qdrant": qdrant, "redis": redis}
    all_ok = all(c["ok"] for c in checks.values())
    return {
        "status": "ok" if all_ok else "degraded",
        "app": settings.app_name,
        "checks": checks,
    }
