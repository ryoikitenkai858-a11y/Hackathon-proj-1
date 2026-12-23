"""Generate the demo seed PDF for the citation viewer (spec §11.2.3).

Creates `data/seed_pdfs/demo-ncert-ch12.pdf` — a 216-page chapter stand-in
whose pages 210–213 carry the real electricity passages the demo corpus is
seeded with (so `[NCERT p.213 ✓]` pills open the exact page and the yellow
bbox overlay lands on the cited sentence). All other pages are clearly
labeled placeholders — no fabricated textbook prose.

Usage:
    python -m app.scripts.make_demo_pdf
"""
from __future__ import annotations

from pathlib import Path

import fitz  # pymupdf

PAGE_W, PAGE_H = 595.28, 841.89  # A4 points

# (ncert_page, bbox normalized [x0,y0,x1,y1], heading, body)
CONTENT_PAGES: list[tuple[int, tuple[float, float, float, float], str, str]] = [
    (
        210,
        (0.10, 0.22, 0.90, 0.38),
        "12.2 Electric Current and Ohm's Law",
        "Ohm's law states V = I R at constant temperature. Resistance "
        "measures how strongly a conductor opposes current flow and is "
        "measured in ohm; a 6 ohm resistor across a 12 V cell draws 2 A.",
    ),
    (
        211,
        (0.10, 0.30, 0.90, 0.50),
        "12.3 Potential Difference",
        "The potential difference between two points in a circuit is the work "
        "done in moving a unit charge between them. Instruments called "
        "voltmeters are connected in parallel to measure it.",
    ),
    (
        212,
        (0.12, 0.55, 0.88, 0.70),
        "12.5 Resistors in Series",
        "In a series circuit the same current flows through every component "
        "and resistances add directly: Rs = R1 + R2. Two 6 ohm resistors in "
        "series therefore give 12 ohm total, unlike the parallel case where "
        "the equivalent resistance falls.",
    ),
    (
        213,
        (0.12, 0.31, 0.88, 0.47),
        "12.6 Resistors in Parallel",
        "In a parallel circuit the potential difference across each resistor "
        "is the same while the current splits between branches. The "
        "equivalent resistance obeys 1/Rp = 1/R1 + 1/R2, so two 6 ohm "
        "resistors in parallel give 3 ohm total.",
    ),
]

PLACEHOLDER = (
    "VidyaQuest demo build — placeholder page.\n"
    "The full NCERT chapter is ingested server-side via `make seed`; only "
    "pages 210–213 carry excerpt content in this fixture."
)


def build(path: Path) -> Path:
    doc = fitz.open()
    content_by_page = {p: (bbox, heading, body) for p, bbox, heading, body in CONTENT_PAGES}

    for page_no in range(1, 217):
        page = doc.new_page(width=PAGE_W, height=PAGE_H)
        page.insert_text(
            (50, 50),
            f"NCERT Class 10 · Science · Chapter 12 — Electricity  ·  p.{page_no}",
            fontsize=9,
            color=(0.4, 0.4, 0.4),
        )
        if page_no in content_by_page:
            bbox, heading, body = content_by_page[page_no]
            rect = fitz.Rect(
                bbox[0] * PAGE_W, bbox[1] * PAGE_H, bbox[2] * PAGE_W, bbox[3] * PAGE_H
            )
            page.draw_rect(rect, color=(0.85, 0.85, 0.85), width=0.5)
            page.insert_text(
                (rect.x0, rect.y0 - 8), heading, fontsize=13, color=(0.1, 0.1, 0.3)
            )
            page.insert_textbox(rect, body, fontsize=11, lineheight=1.4)
        else:
            page.insert_textbox(
                fitz.Rect(70, 300, PAGE_W - 70, 420),
                PLACEHOLDER,
                fontsize=11,
                color=(0.55, 0.55, 0.55),
                align=fitz.TEXT_ALIGN_CENTER,
            )

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()
    return path


def main() -> None:
    from app.config import settings

    out = settings.resolve_dir(settings.seed_pdfs_dir) / "demo-ncert-ch12.pdf"
    result = build(out)
    print(f"WROTE {result} ({result.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
