"""Phase 3 tests — Indic voice STT/TTS with graceful fallbacks (spec §4)."""
from __future__ import annotations

import base64
import sys

import pytest

from app.config import settings
from app.voice import indic_voice


@pytest.fixture(autouse=True)
def no_network_tts(monkeypatch):
    """Force the edge-tts import to fail so tests never touch the network."""
    monkeypatch.setitem(sys.modules, "edge_tts", None)
    monkeypatch.setattr(settings, "sarvam_api_key", "")


class TestTTS:
    async def test_no_key_falls_back_to_browser(self):
        result = await indic_voice.tts("வணக்கம் நண்பரே", lang="ta")
        assert result.url is None
        assert result.provider == "browser"
        assert result.fallback == "web_speech"

    async def test_cache_hit_skips_synthesis(self, tmp_path, monkeypatch):
        monkeypatch.setattr(settings, "storage_dir", tmp_path)
        text = "cached hello world"
        path = indic_voice._cache_path(text, "ta")
        path.write_bytes(b"ID3FAKEMP3")
        result = await indic_voice.tts(text, lang="ta")
        assert result.cached is True
        assert result.provider == "cache"
        assert result.url.endswith(path.name)

    async def test_sarvam_success_writes_cache(self, tmp_path, monkeypatch):
        monkeypatch.setattr(settings, "storage_dir", tmp_path)
        monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

        class FakeResp:
            def raise_for_status(self):
                return None

            def json(self):
                return {"audios": [base64.b64encode(b"FAKEMP3AUDIO").decode()]}

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def post(self, *a, **k):
                return FakeResp()

        monkeypatch.setattr(indic_voice.httpx, "AsyncClient", FakeClient)
        result = await indic_voice.tts("வணக்கம்", lang="ta")
        assert result.provider == "sarvam"
        assert result.url is not None
        # second call served from disk
        again = await indic_voice.tts("வணக்கம்", lang="ta")
        assert again.cached is True

    async def test_empty_text(self):
        result = await indic_voice.tts("   ")
        assert result.url is None
        assert result.provider == "none"


class TestSTT:
    async def test_no_key_returns_browser_fallback(self):
        result = await indic_voice.stt(b"\x00\x01audio-bytes")
        assert result.text is None
        assert result.provider == "browser"
        assert result.fallback == "web_speech"
        assert "webkitSpeechRecognition" in result.detail

    async def test_empty_audio(self):
        result = await indic_voice.stt(b"")
        assert result.text is None
        assert result.provider == "none"

    async def test_sarvam_transcript(self, monkeypatch):
        monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

        class FakeResp:
            def raise_for_status(self):
                return None

            def json(self):
                return {"transcript": "parallel resistance enna aagum"}

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def post(self, *a, **k):
                return FakeResp()

        monkeypatch.setattr(indic_voice.httpx, "AsyncClient", FakeClient)
        result = await indic_voice.stt(b"bytes")
        assert result.provider == "sarvam"
        assert result.text == "parallel resistance enna aagum"


class TestServeCached:
    def test_path_traversal_blocked(self, tmp_path, monkeypatch):
        monkeypatch.setattr(settings, "storage_dir", tmp_path)
        (tmp_path / "voice").mkdir()
        (tmp_path / "voice" / "ok.mp3").write_bytes(b"x")
        assert indic_voice.serve_cached_audio("ok.mp3") is not None
        assert indic_voice.serve_cached_audio("../evil.mp3") is None
        assert indic_voice.serve_cached_audio("missing.mp3") is None
