"""Stage B tests — ASR cleanup, language detection, dual query (spec §5)."""
from __future__ import annotations

from app.rag.query_processor import (
    detect_language,
    extract_symbols,
    normalize_asr,
    process_query,
)


class TestLanguageDetection:
    def test_english(self):
        assert detect_language("What is resistance?") == "en"

    def test_tamil_script(self):
        assert detect_language("மின்தடை என்றால் என்ன?") == "ta"

    def test_code_mix_tamil_script(self):
        assert detect_language("resistance என்றால் என்ன?") == "code_mix_ta_en"

    def test_tanglish_romanized(self):
        # spec example: Tanglish typed in Latin script
        assert detect_language("oms laa parallel resistance enna aagum") == "code_mix_ta_en"


class TestAsrNormalization:
    def test_spec_example(self):
        cleaned = normalize_asr("oms laa parallel resistance enna aagum")
        assert "ohm" in cleaned
        assert "parallel" in cleaned and "resistance" in cleaned
        assert "enna" not in cleaned.split()  # filler removed

    def test_lowercase_and_whitespace(self):
        assert normalize_asr("  V = IR   Law  ") == "v = ir law"

    def test_preserves_symbols(self):
        assert "1/rp = 1/r1" in normalize_asr("1/Rp = 1/R1")


class TestSymbolExtraction:
    def test_formula(self):
        assert any("V=IR" in s.replace(" ", "") for s in extract_symbols("V = IR"))
        assert any("1/Rp" in s.replace(" ", "") for s in extract_symbols("use 1/Rp = 1/R1 + 1/R2"))

    def test_units_and_ohm(self):
        syms = extract_symbols("a 6 Ω resistor and 2 A current")
        assert any("6" in s for s in syms)

    def test_dedup(self):
        syms = extract_symbols("ohm and ohm and Ω")
        lowered = [s.lower() for s in syms]
        assert len(lowered) == len(set(lowered))


class TestProcessQuery:
    async def test_topical_query_fallback(self):
        q = await process_query(
            "explain resistors in parallel with 6 ohm example", llm=None
        )
        assert q.lang == "en"
        assert q.query_type == "TOPICAL"
        assert q.fallback_used is True
        assert "parallel" in q.canonical_en_query
        assert q.native_query  # deterministic passthrough, never empty

    async def test_vague_goal_detection(self):
        q = await process_query("I want to learn the whole chapter", llm=None)
        assert q.query_type == "GOAL_OR_VAGUE"

    async def test_concept_scope_boost(self):
        q = await process_query(
            "what is equivalent resistance",
            llm=None,
            concept_id="concept-parallel",
            predecessor_ids=["concept-ohms-law"],
        )
        assert q.concept_scope == ["concept-parallel", "concept-ohms-law"]

    async def test_llm_rewrite_used_when_available(self):
        from app.tests.fake_llm import ScriptedLLM

        llm = ScriptedLLM([
            {
                "native_query": "parallel resistance enna aagum",
                "canonical_en_query": "equivalent resistance of parallel resistors",
                "extracted_symbols": ["R_eq"],
            }
        ])
        q = await process_query("parallel resistance enna aagum", llm=llm)
        assert q.canonical_en_query == "equivalent resistance of parallel resistors"
        assert "R_eq" in q.extracted_symbols
        assert q.fallback_used is False
        assert llm.calls == 1

    async def test_llm_failure_degrades_cleanly(self):
        from app.tests.fake_llm import ScriptedLLM

        llm = ScriptedLLM([])  # raises on call
        q = await process_query("what is current", llm=llm)
        assert q.fallback_used is True
        assert "current" in q.canonical_en_query
