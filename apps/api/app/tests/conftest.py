"""Shared fixtures: a synthetic NCERT-style Electricity chapter PDF.

Generated with PyMuPDF so pipeline tests exercise the REAL parser
(page numbers, normalized bboxes, headings, figures) without committing
copyrighted NCERT material to the repo.
"""
from __future__ import annotations

from pathlib import Path

import pytest

PAGE_W, PAGE_H = 612, 792  # US Letter in points


def make_electricity_pdf(path: Path) -> Path:
    import pymupdf

    doc = pymupdf.open()

    # ---- Page 1: chapter opener + Ohm's law ------------------------------
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    ret = page.insert_textbox(
        pymupdf.Rect(50, 50, 560, 740),
        (
            "12. Electricity\n\n"
            "Electricity is the flow of electric charge through a conductor. "
            "This chapter develops the ideas of current, potential difference "
            "and resistance, and shows how they combine in circuits.\n\n"
            "12.5 Ohm's law\n"
            "Ohm's law states that the potential difference V across the ends "
            "of a conductor is directly proportional to the current I flowing "
            "through it, provided physical conditions such as temperature "
            "remain unchanged. The constant of proportionality is the "
            "resistance R of the conductor.\n"
            "V = I R\n"
            "The SI unit of resistance is the ohm, written with the symbol Ω. "
            "One ohm equals one volt per ampere. A copper wire has low "
            "resistance while a rubber block has extremely high resistance.\n\n"
            "The graph of potential difference against current for an ohmic "
            "conductor is a straight line passing through the origin, showing "
            "that V is directly proportional to I at constant temperature."
        ),
        fontsize=11,
        fontname="helv",
    )
    assert ret >= 0, f"page 1 text overflowed: {ret}"

    # ---- Page 2: resistors in parallel + worked example ------------------
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    ret = page.insert_textbox(
        pymupdf.Rect(50, 50, 560, 740),
        (
            "12.6 Resistors in parallel\n"
            "When resistors are connected in parallel, the potential difference "
            "across each resistor is the same, while the total current drawn "
            "from the source splits between the branches. The equivalent "
            "resistance Rp of resistors connected in parallel is always smaller "
            "than the smallest individual resistance in the combination.\n"
            "The reciprocal of the equivalent resistance equals the sum of the "
            "reciprocals of the individual resistances:\n"
            "1/Rp = 1/R1 + 1/R2\n"
            "Consider two 6 ohm resistors connected in parallel. The equivalent "
            "resistance is obtained from 1/Rp = 1/6 + 1/6 = 2/6 = 1/3, so "
            "Rp = 3 ohm. Adding a second path always reduces the equivalent "
            "resistance below that of a single branch.\n\n"
            "Example 12.8\n"
            "Two resistors, each of resistance 6 ohm, are connected in parallel "
            "across a 6 V battery. Find the equivalent resistance and the total "
            "current drawn from the battery.\n"
            "Solution: Using 1/Rp = 1/R1 + 1/R2 we get Rp = 3 ohm. The total "
            "current is I = V/Rp = 6 V / 3 ohm = 2 A. Each branch carries 1 A, "
            "and the two branch currents add to the total 2 A.\n\n"
            "In a household wiring system all appliances are connected in "
            "parallel so that each device works independently and receives the "
            "full mains voltage. If one bulb fails the others keep glowing."
        ),
        fontsize=11,
        fontname="helv",
    )
    assert ret >= 0, f"page 2 text overflowed: {ret}"

    # ---- Page 3: figure (V-I graph drawn as vector art) + caption --------
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    page.insert_text(
        (50, 60), "12.7 Characteristic curves", fontsize=12, fontname="helv"
    )
    # frame + axes + curve → vector drawings > 3% of the page area
    page.draw_rect(pymupdf.Rect(70, 100, 470, 340), color=(0, 0, 0), width=1.2)
    page.draw_line((90, 320), (450, 120), color=(0.1, 0.3, 0.8), width=2)
    page.draw_line((90, 320), (450, 320), color=(0, 0, 0), width=1)
    page.draw_line((90, 320), (90, 120), color=(0, 0, 0), width=1)
    page.insert_textbox(
        pymupdf.Rect(70, 360, 540, 500),
        (
            "Figure 12.4: V-I characteristic for an ohmic conductor. The "
            "straight line through the origin shows voltage directly "
            "proportional to current. The slope of the line equals the "
            "resistance of the conductor."
        ),
        fontsize=11,
        fontname="helv",
    )

    # ---- Page 4: long practice section (forces multi-child splitting) ----
    long_text = (
        "12.8 Practice questions\n"
        "Resistors may be combined in series and in parallel to obtain many "
        "different values of equivalent resistance. In a series combination "
        "the same current flows through every resistor and the potential "
        "differences add up. In a parallel combination the potential difference "
        "is the same across every branch and the currents add up. "
    )
    long_text += (
        "A student often confuses the two rules and adds resistances directly "
        "when the resistors are connected in parallel. "
    ) * 6
    long_text += (
        "Remember that adding a parallel path always makes it easier for current "
        "to flow, so the equivalent resistance must fall below the smallest "
        "branch resistance. "
    ) * 6
    long_text += (
        "The heating effect of current is used in electric irons and toasters, "
        "while the magnetic effect of current drives the motors in fans and "
        "mixers. Rating of a fuse wire is written in amperes and the fuse "
        "melts when the current through it exceeds the rated value."
    )
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    ret = page.insert_textbox(
        pymupdf.Rect(50, 50, 560, 740), long_text, fontsize=11, fontname="helv"
    )
    assert ret >= 0, f"page 4 text overflowed: {ret}"

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()
    return path


@pytest.fixture(scope="session")
def electricity_pdf(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("pdfs") / "ncert_ch12_sample.pdf"
    return make_electricity_pdf(path)


@pytest.fixture()
def in_memory_store():
    from app.rag.vector_store import InMemoryVectorStore

    return InMemoryVectorStore()


@pytest.fixture()
def hash_embedder():
    from app.rag.embeddings import HashingEmbedder

    return HashingEmbedder()
