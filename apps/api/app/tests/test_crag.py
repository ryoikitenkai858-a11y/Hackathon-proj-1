"""Stage D tests — CRAG thresholds + Tavily academic allowlist (spec §5)."""
from __future__ import annotations

from app.rag.crag import (
    TRUSTED_DOMAINS,
    crag_gate,
    grade_retrieval,
    is_trusted_domain,
    split_web_chunks,
    to_web_chunks,
)


class TestGradeRetrieval:
    def test_correct_thresholds(self):
        # top >= 0.72 AND >= 2 chunks >= 0.55
        assert grade_retrieval(0.80, [0.80, 0.60, 0.30]) == "CORRECT"

    def test_high_top_but_single_strong_chunk_is_ambiguous(self):
        assert grade_retrieval(0.80, [0.80, 0.40, 0.30]) == "AMBIGUOUS"

    def test_ambiguous_band(self):
        assert grade_retrieval(0.50, [0.50, 0.40]) == "AMBIGUOUS"
        assert grade_retrieval(0.45, [0.45]) == "AMBIGUOUS"

    def test_incorrect_below_floor(self):
        assert grade_retrieval(0.44, [0.44, 0.20]) == "INCORRECT"
        assert grade_retrieval(0.0, []) == "INCORRECT"


class TestAllowlist:
    def test_all_spec_domains_trusted(self):
        expected = {
            "ncert.nic.in", "epathshala.nic.in", "diksha.gov.in", "nptel.ac.in",
            "swayam.gov.in", "khanacademy.org", "openstax.org", "ocw.mit.edu",
            "libretexts.org", "brilliant.org", "geeksforgeeks.org",
            "mdn.mozilla.org", "docs.python.org", "en.wikipedia.org", "who.int",
        }
        assert expected <= set(TRUSTED_DOMAINS)

    def test_subdomain_and_www_match(self):
        assert is_trusted_domain("https://www.ncert.nic.in/textbook.php")
        assert is_trusted_domain("https://ocw.mit.edu/courses/8.01")
        assert is_trusted_domain("en.wikipedia.org")

    def test_evil_domains_rejected(self):
        assert not is_trusted_domain("https://evil.example.com/steal")
        assert not is_trusted_domain("https://ncert.nic.in.evil.com/")
        assert not is_trusted_domain("https://nottrusted.org")


class TestWebChunking:
    def test_split_by_size(self):
        text = "\n".join(f"Paragraph {i} " + "word " * 40 for i in range(20))
        chunks = split_web_chunks(text, max_tokens=50)
        assert len(chunks) > 1
        assert all(len(c) <= 50 * 4 * 2 for c in chunks)  # ~250tok*4 chars, loose

    def test_to_web_chunks_filters_non_allowlisted(self):
        results = [
            {"url": "https://ncert.nic.in/ch12", "content": "parallel resistance " * 30},
            {"url": "https://spam.example.net/x", "content": "buy now " * 30},
            {"url": "https://www.khanacademy.org/parallel", "content": "circuits " * 30},
        ]
        chunks = to_web_chunks(results)
        assert len(chunks) == 2
        assert all(is_trusted_domain(c.url) for c in chunks)
        assert all(c.source_tier == "VERIFIED_WEB" for c in chunks)
        assert all(c.retrieved_at for c in chunks)


class TestCragGate:
    async def test_correct_skips_web(self, monkeypatch):
        called = {"n": 0}

        async def fake_tavily(*a, **k):
            called["n"] += 1
            return []

        monkeypatch.setattr("app.rag.crag.tavily_search", fake_tavily)
        gate = await crag_gate(top_score=0.85, scores=[0.85, 0.70], query_text="x")
        assert gate.verdict == "CORRECT"
        assert gate.web_fallback is False
        assert called["n"] == 0

    async def test_incorrect_without_key_is_insufficient(self, monkeypatch):
        monkeypatch.setattr("app.rag.crag.settings.tavily_api_key", "")
        gate = await crag_gate(top_score=0.10, scores=[0.10], query_text="vague goal")
        assert gate.verdict == "INSUFFICIENT_VERIFIED_SOURCES"
        assert gate.use_local is False

    async def test_incorrect_with_mocked_web_succeeds(self, monkeypatch):
        async def fake_tavily(*a, **k):
            return [
                {"url": "https://ncert.nic.in/extra", "content": "resistance of parallel combination " * 40},
                {"url": "https://spam.farm/x", "content": "resistance parallel " * 40},
            ]

        monkeypatch.setattr("app.rag.crag.tavily_search", fake_tavily)
        gate = await crag_gate(
            top_score=0.10, scores=[0.10], query_text="resistance parallel"
        )
        assert gate.verdict == "INCORRECT"
        assert gate.web_fallback is True
        assert gate.web_chunks
        assert all(is_trusted_domain(c.url) for c in gate.web_chunks)
        assert all(c.score > 0 for c in gate.web_chunks)

    async def test_ambiguous_merges_web(self, monkeypatch):
        async def fake_tavily(*a, **k):
            return [{"url": "https://ocw.mit.edu/x", "content": "ohm law " * 50}]

        monkeypatch.setattr("app.rag.crag.tavily_search", fake_tavily)
        gate = await crag_gate(
            top_score=0.55, scores=[0.55, 0.40], query_text="ohm law"
        )
        assert gate.verdict == "AMBIGUOUS"
        assert gate.use_local is True
        assert gate.web_fallback is True

    async def test_tavily_unset_returns_empty_not_error(self, monkeypatch):
        monkeypatch.setattr("app.rag.crag.settings.tavily_api_key", "")
        from app.rag.crag import tavily_search

        assert await tavily_search("anything") == []
