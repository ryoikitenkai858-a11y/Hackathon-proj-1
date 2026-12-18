"""Voice + audio routes (spec §10)."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.voice import indic_voice

router = APIRouter(prefix="/api/v1", tags=["voice"])


class TTSBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    lang: str = "ta"
    force_regenerate: bool = False


@router.post("/voice/tts")
async def tts_route(body: TTSBody):
    result = await indic_voice.tts(
        body.text, lang=body.lang, force_regenerate=body.force_regenerate
    )
    return {
        "url": result.url,
        "provider": result.provider,
        "cached": result.cached,
        "fallback": result.fallback,
        "detail": result.detail,
    }


@router.post("/voice/stt")
async def stt_route(file: UploadFile = File(...), lang: str = "ta"):
    audio = await file.read()
    result = await indic_voice.stt(audio, lang=lang, filename=file.filename or "audio.webm")
    return {
        "text": result.text,
        "provider": result.provider,
        "fallback": result.fallback,
        "detail": result.detail,
    }


@router.get("/audio/{filename}")
async def serve_audio(filename: str):
    path = indic_voice.serve_cached_audio(filename)
    if path is None:
        raise HTTPException(404, "audio not found")
    return FileResponse(Path(path), media_type="audio/mpeg")
