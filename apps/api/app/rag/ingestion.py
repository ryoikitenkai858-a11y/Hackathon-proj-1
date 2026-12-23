"""Stage A — async multimodal ingestion (spec §5).

Pipeline: layout-aware PDF parse → hierarchical parent/child chunking along
semantic boundaries → Anthropic-style contextual headers → dual dense+sparse
indexing into Qdrant with page_number + normalized bbox payload.

Docling is primary; PyMuPDF (`fitz`) is the sanctioned lightweight fallback.
"""
from __future__ import annotations

import logging
import math
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.rag.embeddings import Embedder
from app.rag.llm_client import LLMClient
from app.rag.vector_store import ChunkPayload, VectorStore

logger = logging.getLogger(__name__)

# token ≈ 4 chars (English/STEM mix); used for size targets
CHARS_PER_TOKEN = 4
PARENT_TOKEN_RANGE = (1000, 1400)
CHILD_TOKEN_RANGE = (220, 280)
CHILD_OVERLAP_TOKENS = 40

EQUATION_HINT = re.compile(
    r"(=|≈|∫|∑|√|Δ|→|\\frac|\\sqrt|^\s*\(?[A-Za-z]\)?\s*[/^]\s*\()",
    re.MULTILINE,
)
HEADING_HINT = re.compile(r"^\s*(\d+(\.\d+)*)\s+[\S]", re.MULTILINE)


@dataclass
class ParsedElement:
    """One structural element from the PDF (spec §5 Step A1)."""

    doc_id: str
    title: str
    subject: str
    chapter: str
    page_number: int  # 1-indexed
    bbox: list[float]  # [x1, y1, x2, y2] normalized 0..1
    element_type: str  # text | table | equation | figure | example
    raw_text: str
    section_path: str = ""
    language: str = "en"
    is_heading: bool = False

    @property
    def token_estimate(self) -> int:
        return estimate_tokens(self.raw_text)


@dataclass
class ParentChunk:
    chunk_id: str
    doc_id: str
    parent_id: str
    chunk_role: str  # PARENT | CHILD
    section_path: str
    page_number: int
    bbox: list[float]
    element_type: str
    raw_text: str
    contextual_header: str = ""
    concept_id: str = ""
    token_count: int = 0
    parent_ref: str | None = None  # for CHILD: id of parent chunk

    @property
    def embedded_text(self) -> str:
        if self.contextual_header:
            return f"{self.contextual_header}\n{self.raw_text}"
        return self.raw_text


@dataclass
class IngestResult:
    doc_id: str
    parents: list[ParentChunk] = field(default_factory=list)
    children: list[ParentChunk] = field(default_factory=list)
    figures: list[dict[str, Any]] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)


def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN))


# ---------------------------------------------------------------------------
# Step A1 — layout-aware parsing
# ---------------------------------------------------------------------------


def parse_pdf(
    pdf_path: str | Path,
    *,
    doc_id: str | None = None,
    title: str | None = None,
    subject: str = "Science",
    chapter: str = "",
) -> list[ParsedElement]:
    """Parse a PDF into structural elements with page + normalized bbox.

    Primary: Docling (if installed). Fallback: PyMuPDF block parser.
    """
    pdf_path = Path(pdf_path)
    doc_id = doc_id or str(uuid.uuid4())
    title = title or pdf_path.stem

    try:
        return _parse_with_docling(pdf_path, doc_id, title, subject, chapter)
    except Exception as exc:  # ImportError, model-load errors, ...
        logger.warning(
            "Docling unavailable (%s) — falling back to PyMuPDF (spec §5 A1)",
            exc,
        )
        return _parse_with_pymupdf(pdf_path, doc_id, title, subject, chapter)


def _parse_with_docling(
    pdf_path: Path, doc_id: str, title: str, subject: str, chapter: str
) -> list[ParsedElement]:
    from docling.document_converter import DocumentConverter  # type: ignore

    converter = DocumentConverter()
    result = converter.convert(str(pdf_path))
    elements: list[ParsedElement] = []
    md = result.document.export_to_markdown()
    page_no = 1
    for block in md.split("\n\n"):
        text = block.strip()
        if not text:
            continue
        elements.append(
            ParsedElement(
                doc_id=doc_id,
                title=title,
                subject=subject,
                chapter=chapter,
                page_number=page_no,
                bbox=[0.05, 0.05, 0.95, 0.95],
                element_type=_classify(text),
                raw_text=text,
                is_heading=text.lstrip("# ").startswith(tuple("0123456789"))
                and len(text) < 120,
            )
        )
    if not elements:
        raise RuntimeError("Docling produced no elements")
    return elements


def _parse_with_pymupdf(
    pdf_path: Path, doc_id: str, title: str, subject: str, chapter: str
) -> list[ParsedElement]:
    import pymupdf as fitz  # PyMuPDF (fitz alias deprecated)

    doc = fitz.open(str(pdf_path))
    elements: list[ParsedElement] = []
    section_path = ""

    for page_index in range(doc.page_count):
        page = doc.load_page(page_index)
        page_number = page_index + 1
        rect = page.rect
        width = rect.width or 1.0
        height = rect.height or 1.0

        # Line-level extraction so headings INSIDE a text block are detected
        # and section_path tracks the real heading hierarchy.
        blocks = page.get_text("dict")["blocks"]
        text_blocks = [b for b in blocks if b.get("type") == 0]
        text_blocks.sort(key=lambda b: (round(b["bbox"][1], 1), b["bbox"][0]))

        def _flush_segment(
            seg_lines: list[tuple[str, list[float]]], page_no: int, sect: str,
            heading: bool,
        ) -> None:
            if not seg_lines:
                return
            text = "\n".join(t for t, _ in seg_lines).strip()
            if not text:
                return
            xs0 = min(b[0] for _, b in seg_lines)
            ys0 = min(b[1] for _, b in seg_lines)
            xs1 = max(b[2] for _, b in seg_lines)
            ys1 = max(b[3] for _, b in seg_lines)
            elements.append(
                ParsedElement(
                    doc_id=doc_id,
                    title=title,
                    subject=subject,
                    chapter=chapter,
                    page_number=page_no,
                    bbox=[
                        round(xs0 / width, 4),
                        round(ys0 / height, 4),
                        round(xs1 / width, 4),
                        round(ys1 / height, 4),
                    ],
                    element_type=_classify(text),
                    raw_text=text,
                    section_path=sect,
                    is_heading=heading,
                )
            )

        for block in text_blocks:
            seg_lines: list[tuple[str, list[float]]] = []
            seg_is_heading = False
            for line in block.get("lines", []):
                line_text = "".join(
                    span.get("text", "") for span in line.get("spans", [])
                ).strip()
                if not line_text:
                    continue
                lb = line["bbox"]
                if _looks_like_heading(line_text) and len(line_text) <= 120:
                    _flush_segment(
                        seg_lines, page_number, section_path, seg_is_heading
                    )
                    seg_lines = []
                    section_path = _update_section_path(section_path, line_text)
                    seg_lines.append((line_text, list(lb)))
                    seg_is_heading = True
                else:
                    seg_lines.append((line_text, list(lb)))
            _flush_segment(seg_lines, page_number, section_path, seg_is_heading)

        # Figures: embedded images + vector drawings > 3% of the page
        for image_area_bbox in _figure_bboxes(page, width, height):
            elements.append(
                ParsedElement(
                    doc_id=doc_id,
                    title=title,
                    subject=subject,
                    chapter=chapter,
                    page_number=page_number,
                    bbox=image_area_bbox,
                    element_type="figure",
                    raw_text=f"[Figure on page {page_number}]",
                    section_path=section_path,
                )
            )

    doc.close()
    if not elements:
        raise ValueError(f"no text extracted from {pdf_path}")
    return elements


def _figure_bboxes(page, width: float, height: float) -> list[list[float]]:
    import pymupdf as fitz  # PyMuPDF (fitz alias deprecated)

    bboxes: list[list[float]] = []
    min_frac = 0.03
    for img in page.get_images(full=True):
        xref = img[0]
        try:
            rects = page.get_image_rects(xref)
        except Exception:
            rects = []
        for r in rects:
            frac = (r.width * r.height) / (width * height or 1)
            if frac > min_frac:
                bboxes.append(
                    [
                        round(r.x0 / width, 4),
                        round(r.y0 / height, 4),
                        round(r.x1 / width, 4),
                        round(r.y1 / height, 4),
                    ]
                )
    for drawing in page.get_drawings():
        r = drawing.get("rect")
        if r is None:
            continue
        frac = (r.width * r.height) / (width * height or 1)
        if frac > min_frac:
            bboxes.append(
                [
                    round(r.x0 / width, 4),
                    round(r.y0 / height, 4),
                    round(r.x1 / width, 4),
                    round(r.y1 / height, 4),
                ]
            )
    return bboxes


def _looks_like_heading(text: str) -> bool:
    first_line = text.split("\n", 1)[0].strip()
    if len(first_line) > 120:
        return False
    # Section numbers: 12.5, 12.6.1, ... (must contain a dot)
    if re.match(r"^\d+(?:\.\d+)+\s+\S", first_line):
        return True
    # Chapter numbers: "12. Electricity" (digit + dot + space)
    if re.match(r"^\d+\.\s+[A-Z]", first_line):
        return True
    # ALL-CAPS headings only: need >= 4 letters and no equation "=" so
    # lines like "V = I R" are never mistaken for headings.
    alpha = sum(c.isalpha() for c in first_line)
    if alpha >= 4 and first_line.isupper() and "=" not in first_line:
        return True
    return False


def _update_section_path(current: str, heading_text: str) -> str:
    first_line = heading_text.split("\n", 1)[0].strip().lstrip("# ").strip()
    m = re.match(r"^(\d+(?:\.\d+)*)", first_line)
    if m:
        number = m.group(1)
        depth = number.count(".") + 1
        parts = current.split(" > ") if current else []
        # trim to depth-1 then append
        parts = parts[: depth - 1]
        parts.append(first_line)
        return " > ".join(parts)
    return first_line


def _classify(text: str) -> str:
    if EQUATION_HINT.search(text) and len(text) < 400:
        # formula-heavy short block
        if re.search(r"(Example|எடுத்துக்காட்டு)", text, re.IGNORECASE):
            return "example"
        return "equation"
    if re.search(r"(Example\s*\d+)", text, re.IGNORECASE):
        return "example"
    if text.count("|") >= 3 and text.count("\n") >= 1:
        return "table"
    return "text"


# ---------------------------------------------------------------------------
# Step A3 — hierarchical parent-child chunking
# ---------------------------------------------------------------------------


def build_chunks(elements: list[ParsedElement]) -> tuple[list[ParentChunk], list[ParentChunk]]:
    """Split elements into PARENT (~1000-1400 tok) and CHILD (~220-280 tok,
    40-tok overlap) chunks along semantic boundaries. Equations/examples are
    atomic — never sliced in half."""
    parents: list[ParentChunk] = []
    current_texts: list[str] = []
    current_tokens = 0
    current_meta: ParsedElement | None = None

    def flush() -> None:
        nonlocal current_texts, current_tokens, current_meta
        if current_texts and current_meta is not None:
            text = "\n\n".join(current_texts).strip()
            if text:
                parents.append(
                    ParentChunk(
                        chunk_id=str(uuid.uuid4()),
                        doc_id=current_meta.doc_id,
                        parent_id="",
                        chunk_role="PARENT",
                        section_path=current_meta.section_path,
                        page_number=current_meta.page_number,
                        bbox=current_meta.bbox,
                        element_type=current_meta.element_type,
                        raw_text=text,
                        token_count=estimate_tokens(text),
                    )
                )
        current_texts, current_tokens, current_meta = [], 0, None

    for el in elements:
        if el.element_type == "figure":
            flush()
            continue
        el_tokens = el.token_estimate
        atomic = el.element_type in ("equation", "example")

        if current_meta is not None:
            # new section forces a parent break
            section_changed = (
                el.section_path
                and current_meta.section_path
                and el.section_path != current_meta.section_path
            )
            over_target = current_tokens >= PARENT_TOKEN_RANGE[0]
            would_exceed = current_tokens + el_tokens > PARENT_TOKEN_RANGE[1]
            if section_changed or (over_target and would_exceed and not atomic):
                flush()
            elif would_exceed and atomic and current_tokens >= CHILD_TOKEN_RANGE[1]:
                flush()

        if current_meta is None:
            current_meta = el
        current_texts.append(el.raw_text)
        current_tokens += el_tokens
        if current_tokens >= PARENT_TOKEN_RANGE[1]:
            flush()

    flush()

    children: list[ParentChunk] = []
    for parent in parents:
        children.extend(_split_children(parent))

    return parents, children


def _split_children(parent: ParentChunk) -> list[ParentChunk]:
    """Sliding window over sentences: ~240-token children, 40-token overlap.
    Atomic lines (equations/examples) are kept whole."""
    sentences = _sentence_units(parent.raw_text)
    target = sum(CHILD_TOKEN_RANGE) // 2
    overlap = CHILD_OVERLAP_TOKENS

    children: list[ParentChunk] = []
    i = 0
    while i < len(sentences):
        buf: list[str] = []
        tokens = 0
        j = i
        while j < len(sentences) and tokens < CHILD_TOKEN_RANGE[1]:
            unit_tokens = estimate_tokens(sentences[j])
            if buf and tokens + unit_tokens > CHILD_TOKEN_RANGE[1]:
                break
            buf.append(sentences[j])
            tokens += unit_tokens
            j += 1
        if not buf:
            buf = [sentences[i]]
            j = i + 1
        text = " ".join(buf).strip()
        children.append(
            ParentChunk(
                chunk_id=str(uuid.uuid4()),
                doc_id=parent.doc_id,
                parent_id="",
                chunk_role="CHILD",
                section_path=parent.section_path,
                page_number=parent.page_number,
                bbox=parent.bbox,
                element_type=parent.element_type,
                raw_text=text,
                concept_id=parent.concept_id,
                token_count=estimate_tokens(text),
                parent_ref=parent.chunk_id,
            )
        )
        if j >= len(sentences):
            break
        # step back for ~40-token overlap (never infinite)
        back_tokens = 0
        k = j
        while k > i + 1 and back_tokens < overlap:
            k -= 1
            back_tokens += estimate_tokens(sentences[k])
        i = max(k, i + 1)

    return children


def _sentence_units(text: str) -> list[str]:
    """Split into sentence-ish units; equation/example blocks stay atomic."""
    units: list[str] = []
    for paragraph in text.split("\n\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if EQUATION_HINT.search(paragraph) and len(paragraph) < 400:
            units.append(paragraph)  # atomic
            continue
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(])", paragraph)
        units.extend(p.strip() for p in parts if p.strip())
    return units or ([text.strip()] if text.strip() else [])


# ---------------------------------------------------------------------------
# Step A3 — contextual headers (Anthropic-style contextual retrieval)
# ---------------------------------------------------------------------------


def deterministic_header(
    *, title: str, subject: str, chapter: str, section_path: str, element_type: str
) -> str:
    """Graceful fallback when no LLM key is set (spec §0 rule 3)."""
    bits = [f"{title}", chapter or subject, section_path or "introduction"]
    ctx = " | ".join(b for b in bits if b)
    return f"[Context: {ctx} · {element_type}]"


async def add_contextual_headers(
    children: list[ParentChunk],
    *,
    title: str,
    subject: str,
    chapter: str,
    llm: LLMClient | None = None,
    batch_size: int = 8,
) -> None:
    """Prepend a 1-sentence grounding header before embedding each child.

    Uses TIER_FAST LLM when available; otherwise the deterministic template.
    """
    for idx, child in enumerate(children):
        base = deterministic_header(
            title=title,
            subject=subject,
            chapter=chapter,
            section_path=child.section_path,
            element_type=child.element_type,
        )
        if llm is not None and llm.available:
            try:
                result = await llm.complete_json(
                    "Write ONE concise grounding sentence for this textbook excerpt. "
                    'Return JSON {"header": "..."}.\n'
                    f"Document: {title} | {chapter or subject} | "
                    f"{child.section_path or 'intro'}\n"
                    f"Excerpt: {child.raw_text[:1200]}",
                    tier="fast",
                )
                header = str(result.get("header", "")).strip()
                if header:
                    child.contextual_header = (
                        header if header.startswith("[") else f"[Context: {header}]"
                    )
                    continue
            except Exception as exc:
                logger.warning("contextual header LLM failed, using template: %s", exc)
        child.contextual_header = base
        if (idx + 1) % batch_size == 0:
            await _maybe_yield()


async def _maybe_yield() -> None:
    import asyncio

    await asyncio.sleep(0)


# ---------------------------------------------------------------------------
# Step A4 — dual-representation indexing
# ---------------------------------------------------------------------------


async def index_chunks(
    chunks: list[ParentChunk],
    *,
    embedder: Embedder,
    store: VectorStore,
    subject: str = "",
    chapter: str = "",
    batch_size: int = 16,
) -> int:
    """Embed children (dense + sparse) and upsert into the vector store."""
    await store.ensure_collection()
    total = 0
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        embedded = await embedder.embed_documents([c.embedded_text for c in batch])
        points: list[tuple[str, Any, ChunkPayload]] = []
        for chunk, emb in zip(batch, embedded):
            payload = ChunkPayload(
                doc_id=chunk.doc_id,
                parent_id=chunk.parent_ref or chunk.chunk_id,
                subject=subject,
                chapter=chapter,
                concept_id=chunk.concept_id,
                page_number=chunk.page_number,
                bbox=chunk.bbox,
                element_type=chunk.element_type,
                language="en",
                text=chunk.raw_text,
                section_path=chunk.section_path,
            )
            points.append((chunk.chunk_id, emb, payload))
        await store.upsert(points)
        total += len(points)
    return total


async def ingest_pdf(
    pdf_path: str | Path,
    *,
    embedder: Embedder,
    store: VectorStore,
    llm: LLMClient | None = None,
    title: str | None = None,
    subject: str = "Science",
    chapter: str = "",
    doc_id: str | None = None,
) -> IngestResult:
    """Full Stage-A pipeline for one PDF (parse → chunk → headers → index)."""
    elements = parse_pdf(pdf_path, doc_id=doc_id, title=title, subject=subject, chapter=chapter)
    resolved_title = title or Path(pdf_path).stem
    resolved_doc_id = elements[0].doc_id

    parents, children = build_chunks(elements)
    await add_contextual_headers(
        children, title=resolved_title, subject=subject, chapter=chapter, llm=llm
    )
    # parents get headers too (used for hydration in retrieval)
    await add_contextual_headers(
        parents, title=resolved_title, subject=subject, chapter=chapter, llm=llm
    )
    indexed = await index_chunks(
        children, embedder=embedder, store=store, subject=subject, chapter=chapter
    )

    figures = [
        {
            "page_number": el.page_number,
            "bbox": el.bbox,
            "section_path": el.section_path,
        }
        for el in elements
        if el.element_type == "figure"
    ]

    return IngestResult(
        doc_id=resolved_doc_id,
        parents=parents,
        children=children,
        figures=figures,
        stats={
            "elements": len(elements),
            "parents": len(parents),
            "children": len(children),
            "indexed": indexed,
            "figures": len(figures),
        },
    )
