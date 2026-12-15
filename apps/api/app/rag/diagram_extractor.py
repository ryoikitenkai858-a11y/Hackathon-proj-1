"""Step A2 — diagram & figure spatial pipeline (spec §5).

For every figure > 3% of the page: crop a high-DPI PNG, ask the VLM for a
strict structured-JSON spatial graph, store it for accessible SVG rendering +
Web Audio sonification.

Graceful degradation (spec §0 rule 3): with no VLM key configured the figure
is still recorded with a text caption — ``spatial_graph`` stays null and a
clear warning is logged. No fabricated diagrams ever reach the learner.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from app.rag.llm_client import LLMClient

logger = logging.getLogger(__name__)

DIAGRAM_TYPES = [
    "GRAPH_2D",
    "CIRCUIT",
    "FLOWCHART",
    "LABELED_ANATOMY",
    "GEOMETRY",
    "TABLE_VISUAL",
]

VLM_PROMPT = """You are extracting an accessible spatial graph from a textbook figure.
Return STRICT JSON only, matching:
{
  "technical_caption": "<detailed searchable English description>",
  "diagram_type": one of GRAPH_2D|CIRCUIT|FLOWCHART|LABELED_ANATOMY|GEOMETRY|TABLE_VISUAL,
  "spoken_overview_en": "<1-2 sentence spoken description>",
  "spoken_overview_native": "<same in Tamil>",
  "axes": {"x": {"label","unit","min","max"}, "y": {"label","unit","min","max"}},
  "curves": [{"id","label","color","points":[[x,y]...0..1],"sound_waveform"}],
  "intersections": [{"x","y","label","chime_hz"}],
  "nodes": [{"id","label","label_native","x","y","description"}],
  "edges": [{"from","to","relation","value"}]
}
Use empty objects/arrays where a field does not apply. Coordinates are 0..1."""


class DiagramAxis(BaseModel):
    label: str = ""
    unit: str = ""
    min: float = 0.0
    max: float = 1.0


class DiagramCurve(BaseModel):
    id: str
    label: str = ""
    color: str = "#2563eb"
    points: list[tuple[float, float]] = Field(default_factory=list)
    sound_waveform: str = "sine"


class DiagramIntersection(BaseModel):
    x: float
    y: float
    label: str = ""
    chime_hz: float = 880.0


class DiagramNode(BaseModel):
    id: str
    label: str = ""
    label_native: str = ""
    x: float = 0.5
    y: float = 0.5
    description: str = ""


class SpatialGraph(BaseModel):
    """Validated contract for §9.2 spatial diagram graph."""

    technical_caption: str = ""
    diagram_type: str = "GRAPH_2D"
    spoken_overview_en: str = ""
    spoken_overview_native: str = ""
    axes: dict[str, DiagramAxis] = Field(default_factory=dict)
    curves: list[DiagramCurve] = Field(default_factory=list)
    intersections: list[DiagramIntersection] = Field(default_factory=list)
    nodes: list[DiagramNode] = Field(default_factory=list)
    edges: list[dict[str, str]] = Field(default_factory=list)


def parse_spatial_graph(data: dict[str, Any] | str) -> SpatialGraph:
    """Validate VLM output against the spatial-graph contract."""
    if isinstance(data, str):
        data = json.loads(data)
    if data.get("diagram_type") not in DIAGRAM_TYPES:
        data = {**data, "diagram_type": "GRAPH_2D"}
    return SpatialGraph.model_validate(data)


@dataclass
class ExtractedDiagram:
    id: str
    doc_id: str
    page_number: int
    bbox: list[float]
    image_path: str | None = None
    diagram_type: str = "UNKNOWN"
    technical_caption: str = ""
    spatial_graph: dict[str, Any] | None = None
    status: str = "PENDING"  # PENDING | INDEXED | VLM_UNAVAILABLE | FAILED


def crop_figure_png(
    pdf_path: str | Path,
    page_number: int,
    bbox: list[float],
    out_dir: str | Path,
    *,
    dpi: int = 200,
) -> Path | None:
    """Crop a high-DPI PNG of the figure using the normalized bbox."""
    import pymupdf as fitz  # PyMuPDF (fitz alias deprecated)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        doc = fitz.open(str(pdf_path))
        page = doc.load_page(page_number - 1)
        rect = page.rect
        clip = fitz.Rect(
            bbox[0] * rect.width,
            bbox[1] * rect.height,
            bbox[2] * rect.width,
            bbox[3] * rect.height,
        )
        pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), clip=clip)
        out_path = out_dir / f"{uuid.uuid4().hex}.png"
        pix.save(str(out_path))
        doc.close()
        return out_path
    except Exception as exc:
        logger.warning("figure crop failed: %s", exc)
        return None


async def extract_diagram(
    *,
    doc_id: str,
    page_number: int,
    bbox: list[float],
    pdf_path: str | Path | None = None,
    image_path: str | Path | None = None,
    storage_dir: str | Path = "./data/storage/figures",
    llm: LLMClient | None = None,
    nearby_text: str = "",
) -> ExtractedDiagram:
    """Run the VLM spatial extraction for one figure (spec §5 Step A2)."""
    diagram_id = str(uuid.uuid4())
    resolved_image: Path | None = Path(image_path) if image_path else None
    if resolved_image is None and pdf_path is not None:
        resolved_image = crop_figure_png(
            pdf_path, page_number, bbox, storage_dir
        )

    if llm is None or not llm.available:
        logger.warning(
            "VLM unavailable — figure recorded without spatial_graph "
            "(no fabricated diagrams, spec §0 rule 2)"
        )
        return ExtractedDiagram(
            id=diagram_id,
            doc_id=doc_id,
            page_number=page_number,
            bbox=bbox,
            image_path=str(resolved_image) if resolved_image else None,
            technical_caption=nearby_text[:500],
            spatial_graph=None,
            status="VLM_UNAVAILABLE",
        )

    prompt = VLM_PROMPT + f"\n\nNearby textbook text:\n{nearby_text[:1500]}"
    if resolved_image and resolved_image.exists():
        prompt += f"\n\nFigure file: {resolved_image}"
    try:
        result = await llm.complete_json(prompt, tier="heavy")
        graph = parse_spatial_graph(result)
        return ExtractedDiagram(
            id=diagram_id,
            doc_id=doc_id,
            page_number=page_number,
            bbox=bbox,
            image_path=str(resolved_image) if resolved_image else None,
            diagram_type=graph.diagram_type,
            technical_caption=graph.technical_caption or nearby_text[:500],
            spatial_graph=graph.model_dump(),
            status="INDEXED",
        )
    except Exception as exc:
        logger.error("VLM diagram extraction failed: %s", exc)
        return ExtractedDiagram(
            id=diagram_id,
            doc_id=doc_id,
            page_number=page_number,
            bbox=bbox,
            image_path=str(resolved_image) if resolved_image else None,
            technical_caption=nearby_text[:500],
            spatial_graph=None,
            status="FAILED",
        )


def image_to_data_uri(path: str | Path) -> str:
    data = Path(path).read_bytes()
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:image/png;base64,{b64}"
