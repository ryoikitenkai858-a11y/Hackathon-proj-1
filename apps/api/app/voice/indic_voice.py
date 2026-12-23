"""Indic voice — Sarvam AI STT/TTS with graceful fallbacks (spec §4, §10).

Primary: Sarvam AI (`bulbul` TTS / `saaras` STT).
Fallbacks: edge-tts (if installed) → browser Web Speech API (client-side).
Audio is cached on disk under STORAGE_DIR/voice/ (sha256 of text+lang) so
repeat quests never re-synthesize.

When SARVAM_API_KEY is unset we return a clear `fallback` marker instead of
pretending synthesis happened (spec §0 rule 3).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
SARVAM_TIMEOUT_S = 20.0


@dataclass
class TTSResult:
    url: str | None          # relative audio URL when synthesized/cached
    provider: str            # sarvam | edge_tts | cache | browser
    cached: bool = False
    fallback: str | None = None  # set when degraded: "web_speech"
    detail: str = ""


@dataclass
class STTResult:
    text: str | None
    provider: str            # sarvam | whisper | browser
    fallback: str | None = None
    detail: str = ""


def _cache_dir() -> Path:
    path = Path(settings.storage_dir) / "voice"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cache_key(text: str, lang: str) -> str:
    digest = hashlib.sha256(f"{lang}:{text}".encode("utf-8")).hexdigest()
    return digest


def _cache_path(text: str, lang: str) -> Path:
    return _cache_dir() / f"{_cache_key(text, lang)}.mp3"


async def tts(text: str, lang: str = "ta", *, force_regenerate: bool = False) -> TTSResult:
    """Text-to-speech with disk cache → Sarvam → edge-tts → browser fallback."""
    if not text.strip():
        return TTSResult(url=None, provider="none", detail="empty text")

    cache = _cache_path(text, lang)
    if cache.exists() and not force_regenerate:
        return TTSResult(
            url=f"/api/v1/audio/{cache.name}", provider="cache", cached=True
        )

    api_key = settings.sarvam_api_key
    if api_key:
        try:
            async with httpx.AsyncClient(timeout=SARVAM_TIMEOUT_S) as client:
                resp = await client.post(
                    SARVAM_TTS_URL,
                    headers={"api-subscription-key": api_key},
                    json={
                        "inputs": [{"text": text, "target_language_code": lang}],
                        "model": "bulbul:v2",
                        "output_format": "mp3",
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
            audio_b64 = None
            audios = payload.get("audios") or payload.get("output") or []
            if audios:
                audio_b64 = audios[0] if isinstance(audios[0], str) else audios[0].get("audio")
            if audio_b64:
                import base64

                cache.write_bytes(base64.b64decode(audio_b64))
                return TTSResult(
                    url=f"/api/v1/audio/{cache.name}", provider="sarvam"
                )
        except Exception as exc:
            logger.warning("Sarvam TTS failed, trying fallbacks: %s", exc)

    # edge-tts (optional dependency; needs network on first run)
    try:
        import edge_tts  # type: ignore

        communicate = edge_tts.Communicate(text, _edge_voice_for(lang))
        audio_bytes = b""
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_bytes += chunk["data"]
        if audio_bytes:
            cache.write_bytes(audio_bytes)
            return TTSResult(url=f"/api/v1/audio/{cache.name}", provider="edge_tts")
    except Exception as exc:
        logger.info("edge-tts unavailable (%s) — browser Web Speech fallback", exc)

    return TTSResult(
        url=None,
        provider="browser",
        fallback="web_speech",
        detail="no server-side TTS available; client should use speechSynthesis",
    )


def _edge_voice_for(lang: str) -> str:
    return {
        "ta": "ta-IN-Neural2-A",
        "hi": "hi-IN-IN3-A",
        "en": "en-IN-Neural2-A",
    }.get(lang[:5], "en-IN-Neural2-A")


async def stt(audio_bytes: bytes, *, lang: str = "ta", filename: str = "audio.webm") -> STTResult:
    """Speech-to-text: Sarvam saaras → whisper (if key) → browser Web Speech."""
    if not audio_bytes:
        return STTResult(text=None, provider="none", detail="empty audio")

    api_key = settings.sarvam_api_key
    if api_key:
        try:
            async with httpx.AsyncClient(timeout=SARVAM_TIMEOUT_S) as client:
                resp = await client.post(
                    SARVAM_STT_URL,
                    headers={"api-subscription-key": api_key},
                    files={"file": (filename, audio_bytes)},
                    data={
                        "model": "saaras:v2.5",
                        "language_code": lang,
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
            transcript = payload.get("transcript") or payload.get("text")
            if transcript:
                return STTResult(text=str(transcript), provider="sarvam")
        except Exception as exc:
            logger.warning("Sarvam STT failed: %s", exc)

    return STTResult(
        text=None,
        provider="browser",
        fallback="web_speech",
        detail="no server-side STT configured; client should capture via "
        "webkitSpeechRecognition and POST text",
    )


def serve_cached_audio(filename: str) -> Path | None:
    """Resolve a cached audio file (basename only — no path traversal)."""
    safe = Path(filename).name
    path = _cache_dir() / safe
    return path if path.exists() else None
