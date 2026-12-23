"""Demo & proof-artifact routes (spec §11.2.2 +5 Days, §12 /metrics, §5 PDF).

- `POST /demo/fast-forward-days` — FSRS time travel for the Shield-HP decay
  demo (shifts each card's review history back N days, recomputes HP).
- `GET /metrics` — serves the eval harness JSON (Phase 6) to the dashboard.
- `GET /docs/{doc_id}/pdf` — serves an ingested seed PDF for the citation
  viewer (bbox overlay is drawn client-side from the citation).
"""
from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.config import settings
from app.deps import get_repository
from app.routers.campaigns import resolve_user

router = APIRouter(prefix="/api/v1", tags=["demo"])

_DOC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class FastForwardBody(BaseModel):
    days: int = Field(default=5, ge=1, le=365)
    campaign_id: str | None = None


def _tz(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


@router.post("/demo/fast-forward-days")
async def fast_forward_days(
    body: FastForwardBody,
    x_user_email: str | None = Header(default=None),
    repo=Depends(get_repository),
):
    """Simulate N days passing: shift FSRS review history back and recompute
    Shield HP (spec §11.2.2 '+5 Days Sim' HUD button, §6.4 decay)."""
    from app.adaptive.fsrs_engine import deserialize_card, read_shield, serialize_card

    user = await resolve_user(repo, x_user_email)
    states = await repo.list_learner_states(user.id, body.campaign_id)
    delta = timedelta(days=body.days)

    updated: list[dict[str, Any]] = []
    for st in states:
        if not st.fsrs_state:
            continue
        card = deserialize_card(st.fsrs_state)
        if getattr(card, "last_review", None) is None:
            continue  # nothing reviewed yet — nothing to decay
        before = read_shield(card)
        last_review = _tz(card.last_review) - delta
        due = _tz(card.due) - delta if getattr(card, "due", None) else None
        try:
            card = replace(card, last_review=last_review, due=due)
        except Exception:  # frozen/slots variants
            card.last_review = last_review
            if due is not None:
                card.due = due
        after = read_shield(card)
        st.fsrs_state = serialize_card(card)
        st.fsrs_shield_hp = after.hp
        st.fsrs_due_at = getattr(card, "due", None)
        await repo.save_learner_state(st)
        updated.append(
            {
                "node_id": st.node_id,
                "hp_before": before.hp,
                "hp_after": after.hp,
                "state_before": before.state.value,
                "state_after": after.state.value,
                "due_at": st.fsrs_due_at.isoformat() if st.fsrs_due_at else None,
            }
        )

    return {
        "days": body.days,
        "simulated_at": datetime.now(timezone.utc).isoformat(),
        "updated": updated,
        "message": (
            f"Simulated {body.days} day(s) of FSRS decay across "
            f"{len(updated)} card(s)."
        ),
    }


@router.get("/metrics")
async def metrics():
    """Eval-harness proof artifacts (Phase 6) for the judge dashboard."""
    base = settings.resolve_dir(settings.evals_results_dir)
    out: dict[str, Any] = {"available": []}
    for key, filename in (
        ("ragas", "ragas_eval.json"),
        ("sympy", "sympy_stress.json"),
        ("student_study", "student_study.json"),
    ):
        path = base / filename
        if path.is_file():
            try:
                out[key] = json.loads(path.read_text(encoding="utf-8"))
                out["available"].append(key)
            except (OSError, json.JSONDecodeError) as exc:
                out[f"{key}_error"] = str(exc)
    out["results_dir"] = str(base)
    return out


@router.get("/docs/{doc_id}/pdf")
async def serve_doc_pdf(doc_id: str):
    if not _DOC_ID_RE.match(doc_id):
        raise HTTPException(400, "invalid document id")
    directory = settings.resolve_dir(settings.seed_pdfs_dir)
    path = (directory / f"{doc_id}.pdf").resolve()
    # path-traversal guard: must stay inside the seed dir
    if directory.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "document not found")
    return FileResponse(path, media_type="application/pdf")
