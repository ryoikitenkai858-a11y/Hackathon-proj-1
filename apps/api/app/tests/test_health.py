"""Unit tests for the /health endpoint (spec Phase 1 acceptance:
/health checks Postgres + Qdrant + Redis).

The sandbox has no infra running, so all three checks are expected to report
ok=false gracefully — the endpoint must never raise and must always cover
all three components.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_health_covers_all_three_components():
    with TestClient(app) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in ("ok", "degraded")
    assert set(body["checks"].keys()) == {"postgres", "qdrant", "redis"}
    for name, check in body["checks"].items():
        assert "ok" in check, f"{name} check missing 'ok'"
        assert "latency_ms" in check, f"{name} check missing 'latency_ms'"


def test_health_degraded_without_services():
    with TestClient(app) as client:
        body = client.get("/health").json()
    # No Postgres/Qdrant/Redis running in unit-test env -> degraded, not 5xx.
    assert body["status"] == "degraded"
    assert all(check["ok"] is False for check in body["checks"].values())


def test_api_health_alias():
    with TestClient(app) as client:
        resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert set(resp.json()["checks"].keys()) == {"postgres", "qdrant", "redis"}


def test_root_reports_scaffold():
    with TestClient(app) as client:
        body = client.get("/").json()
    assert body["app"] == "VidyaQuest"
    assert body["health"] == "/health"
