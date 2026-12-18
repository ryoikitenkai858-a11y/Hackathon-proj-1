"""Step A2 tests — figure cropping + VLM spatial-graph contract (spec §5)."""
from __future__ import annotations

from pathlib import Path

from app.rag.diagram_extractor import (
    crop_figure_png,
    extract_diagram,
    parse_spatial_graph,
)


VALID_GRAPH = {
    "technical_caption": "Straight line V-I graph through the origin for an ohmic conductor",
    "diagram_type": "GRAPH_2D",
    "spoken_overview_en": "A straight line showing voltage directly proportional to current.",
    "spoken_overview_native": "மின்னழுத்தம் நேராக விகிதசமமாக உள்ளது.",
    "axes": {
        "x": {"label": "Current (I)", "unit": "A", "min": 0, "max": 2.0},
        "y": {"label": "Voltage (V)", "unit": "V", "min": 0, "max": 6.0},
    },
    "curves": [
        {"id": "c1", "label": "Resistor R1 (3Ω)", "color": "#2563eb",
         "points": [[0.0, 0.0], [0.5, 0.5], [1.0, 1.0]], "sound_waveform": "sine"}
    ],
    "intersections": [{"x": 0.0, "y": 0.0, "label": "Origin", "chime_hz": 880}],
    "nodes": [],
    "edges": [],
}


class TestSpatialGraphContract:
    def test_valid_graph_parsed(self):
        g = parse_spatial_graph(VALID_GRAPH)
        assert g.diagram_type == "GRAPH_2D"
        assert g.axes["x"].unit == "A"
        assert len(g.curves[0].points) == 3
        assert g.intersections[0].chime_hz == 880

    def test_invalid_type_coerced(self):
        g = parse_spatial_graph({**VALID_GRAPH, "diagram_type": "RANDOM_STUFF"})
        assert g.diagram_type == "GRAPH_2D"

    def test_json_string_accepted(self):
        import json

        g = parse_spatial_graph(json.dumps(VALID_GRAPH))
        assert g.spoken_overview_en.startswith("A straight line")

    def test_missing_fields_defaulted(self):
        g = parse_spatial_graph({"diagram_type": "CIRCUIT"})
        assert g.curves == []
        assert g.nodes == []


class TestCropAndExtract:
    def test_crop_figure_png(self, electricity_pdf, tmp_path):
        # figure on page 3 with ~9% area bbox
        out = crop_figure_png(electricity_pdf, 3, [0.1, 0.12, 0.77, 0.44], tmp_path)
        assert out is not None and out.exists()
        assert out.stat().st_size > 500
        assert out.suffix == ".png"

    async def test_no_vlm_degrades_without_fabrication(self, electricity_pdf, tmp_path):
        result = await extract_diagram(
            doc_id="doc-1",
            page_number=3,
            bbox=[0.1, 0.12, 0.77, 0.44],
            pdf_path=electricity_pdf,
            storage_dir=tmp_path / "figs",
            llm=None,
            nearby_text="Figure 12.4: V-I characteristic for an ohmic conductor.",
        )
        assert result.status == "VLM_UNAVAILABLE"
        assert result.spatial_graph is None  # NEVER fabricated
        assert result.technical_caption.startswith("Figure 12.4")

    async def test_vlm_success_path(self, electricity_pdf, tmp_path):
        from app.tests.fake_llm import ScriptedLLM

        llm = ScriptedLLM([VALID_GRAPH])
        result = await extract_diagram(
            doc_id="doc-1",
            page_number=3,
            bbox=[0.1, 0.12, 0.77, 0.44],
            pdf_path=electricity_pdf,
            storage_dir=tmp_path / "figs",
            llm=llm,
            nearby_text="V-I graph",
        )
        assert result.status == "INDEXED"
        assert result.diagram_type == "GRAPH_2D"
        assert result.spatial_graph is not None
        assert result.spatial_graph["axes"]["y"]["unit"] == "V"

    async def test_vlm_failure_flagged(self, electricity_pdf, tmp_path):
        from app.tests.fake_llm import ScriptedLLM

        llm = ScriptedLLM([])  # raises
        result = await extract_diagram(
            doc_id="doc-1", page_number=3, bbox=[0.1, 0.1, 0.5, 0.4],
            pdf_path=electricity_pdf, storage_dir=tmp_path / "figs",
            llm=llm, nearby_text="x",
        )
        assert result.status == "FAILED"
        assert result.spatial_graph is None
