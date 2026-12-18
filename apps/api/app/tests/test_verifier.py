"""Stage E tests — Gate E1 grounding/entailment + Gate E3 cross-lingual
numeric/unit/negation parity (spec §5)."""
from __future__ import annotations

from app.rag.verifier import (
    extract_equations,
    extract_numbers,
    extract_units,
    verify_grounding,
    verify_lingual_parity,
)


class TestGateE1Grounding:
    async def test_all_citations_valid_passes(self):
        blocks = [
            {"block_id": "b1", "text": "parallel resistance splits current",
             "source_chunk_ids": ["c1", "c2"]},
            {"block_id": "b2", "text": "voltage stays the same",
             "source_chunk_ids": ["c3"]},
        ]
        result = await verify_grounding(blocks, {"c1", "c2", "c3"}, llm=None)
        assert result.passed is True
        assert result.score == 1.0
        assert result.missing_chunk_ids == []

    async def test_unknown_chunk_id_fails(self):
        blocks = [{"block_id": "b1", "text": "claim",
                   "source_chunk_ids": ["ghost-id"]}]
        result = await verify_grounding(blocks, {"c1"}, llm=None)
        assert result.passed is False
        assert result.missing_chunk_ids == ["ghost-id"]

    async def test_block_without_sources_unsupported(self):
        blocks = [{"block_id": "b1", "text": "made up", "source_chunk_ids": []}]
        result = await verify_grounding(blocks, {"c1"}, llm=None)
        assert result.passed is False
        assert result.unsupported_blocks == ["b1"]

    async def test_partial_citations_below_floor(self):
        blocks = [
            {"block_id": "b1", "text": "ok", "source_chunk_ids": ["c1"]},
            {"block_id": "b2", "text": "bad", "source_chunk_ids": []},
            {"block_id": "b3", "text": "bad2", "source_chunk_ids": []},
        ]
        result = await verify_grounding(blocks, {"c1"}, llm=None)
        # (1 + 0.5*0)/3 = 0.33 < 0.85
        assert result.passed is False
        assert result.score < 0.85

    async def test_llm_entailment_labels(self):
        from app.tests.fake_llm import ScriptedLLM

        blocks = [
            {"block_id": "b1", "text": "true claim", "source_chunk_ids": ["c1"]},
            {"block_id": "b2", "text": "half claim", "source_chunk_ids": ["c2"]},
        ]
        llm = ScriptedLLM([
            {"labels": [
                {"block_id": "b1", "label": "SUPPORTED"},
                {"block_id": "b2", "label": "PARTIAL"},
            ]}
        ])
        result = await verify_grounding(blocks, {"c1", "c2"}, llm=llm)
        assert result.entailment_llm_used is True
        assert result.score == 0.75  # (1 + 0.5) / 2
        assert result.passed is False  # 0.75 < 0.85 floor


class TestExtractors:
    def test_numbers_skip_section_refs_semantics(self):
        nums = extract_numbers("Section 12.6 has 6 ohm and 3 A")
        assert "6" in nums and "3" in nums

    def test_units(self):
        units = extract_units("6 Ω at 2 A and 12 V, power 24 W")
        assert "Ω" in units and "A" in units and "V" in units and "W" in units

    def test_equations(self):
        eqs = extract_equations("the relation V = I R holds")
        assert any("V=I R".replace(" ", "") in e.replace(" ", "") or "V=IR" in e.replace(" ", "") for e in eqs)


class TestGateE3Parity:
    def test_identical_text_passes(self):
        text = "Two 6 Ω resistors in parallel give Rp = 3 Ω, current does not increase."
        result = verify_lingual_parity(text, text)
        assert result.passed is True
        assert result.issues == []

    def test_number_drift_3_to_30_flagged(self):
        result = verify_lingual_parity(
            "equivalent resistance is 3 Ω", "சமமான மின்தடை 30 Ω"
        )
        assert result.passed is False
        kinds = {i.kind for i in result.issues}
        assert "NUMBER" in kinds
        assert any("30" in (i.rendered_value or "") for i in result.issues)

    def test_dropped_number_flagged(self):
        result = verify_lingual_parity("current is 2 A", "current is A")
        assert result.passed is False
        assert any(i.kind == "NUMBER" for i in result.issues)

    def test_dropped_unit_flagged(self):
        result = verify_lingual_parity(
            "resistance 6 Ω", "resistance 6"
        )
        assert result.passed is False
        assert any(i.kind == "UNIT" for i in result.issues)

    def test_lost_negation_flagged(self):
        result = verify_lingual_parity(
            "resistance does not increase in parallel",
            "resistance increases in parallel",
        )
        assert result.passed is False
        # both negation-loss and antonym flip visible
        kinds = {i.kind for i in result.issues}
        assert "NEGATION" in kinds

    def test_antonym_flip_flagged(self):
        result = verify_lingual_parity(
            "current decreases when resistance increases",
            "current increases when resistance increases",
        )
        assert result.passed is False
        assert any(i.kind == "ANTONYM" for i in result.issues)

    def test_tamil_negation_counts(self):
        result = verify_lingual_parity(
            "voltage does not change", "மின்னழுத்தம் மாறவில்லை"
        )
        assert all(i.kind != "NEGATION" for i in result.issues)

    def test_equation_alteration_flagged(self):
        result = verify_lingual_parity(
            "use 1/Rp = 1/R1 + 1/R2", "use 1/Rp = 1/R1 - 1/R2"
        )
        assert result.passed is False
        assert any(i.kind == "EQUATION" for i in result.issues)
