"""Seed pre-indexed textbooks end-to-end (spec §5 Stage A trigger).

Usage:
    # Full pipeline (requires Postgres + Qdrant running):
    python -m app.scripts.seed_textbooks \
        --pdf ../../data/seed_pdfs/ncert_class10_ch12_electricity.pdf \
        --title "NCERT Class 10 Science" --chapter "Ch. 12 Electricity" \
        --subject Science

    # Dry-run: parse + chunk stats only, no infra needed:
    python -m app.scripts.seed_textbooks --pdf <path> --dry-run

Real NCERT / NPTEL PDFs go in data/seed_pdfs/ (see README there).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
logger = logging.getLogger("seed_textbooks")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ingest a textbook PDF end-to-end")
    p.add_argument("--pdf", required=True, help="path to the PDF file")
    p.add_argument("--title", default=None, help="document title")
    p.add_argument("--subject", default="Science")
    p.add_argument("--chapter", default="")
    p.add_argument("--doc-id", default=None, help="reuse an existing document id")
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="parse + chunk only; print stats (no Postgres/Qdrant needed)",
    )
    p.add_argument("--json", action="store_true", help="print stats as JSON")
    return p


async def run(args: argparse.Namespace) -> int:
    from app.rag.ingestion import build_chunks, parse_pdf

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        logger.error("PDF not found: %s", pdf_path)
        return 2

    title = args.title or pdf_path.stem
    logger.info("parsing %s ...", pdf_path)
    elements = parse_pdf(
        pdf_path,
        doc_id=args.doc_id,
        title=title,
        subject=args.subject,
        chapter=args.chapter,
    )
    parents, children = build_chunks(elements)
    stats = {
        "doc_id": elements[0].doc_id,
        "title": title,
        "elements": len(elements),
        "pages": max(e.page_number for e in elements),
        "parents": len(parents),
        "children": len(children),
        "figures": sum(1 for e in elements if e.element_type == "figure"),
        "equations": sum(1 for e in elements if e.element_type == "equation"),
        "sections": sorted({e.section_path for e in elements if e.section_path}),
    }
    logger.info(
        "parsed %d elements (%d parents, %d children, %d figures)",
        stats["elements"],
        stats["parents"],
        stats["children"],
        stats["figures"],
    )

    if args.dry_run:
        print(json.dumps(stats, indent=2, ensure_ascii=False) if args.json else stats)
        return 0

    # ---- full pipeline: headers + embed + index + graph -------------------
    from app.rag.embeddings import get_embedder
    from app.rag.graph_builder import build_dag_from_sections
    from app.rag.ingestion import add_contextual_headers, index_chunks
    from app.rag.vector_store import QdrantVectorStore

    embedder = get_embedder()
    store = QdrantVectorStore()

    logger.info("adding contextual headers ...")
    await add_contextual_headers(
        children, title=title, subject=args.subject, chapter=args.chapter
    )
    await add_contextual_headers(
        parents, title=title, subject=args.subject, chapter=args.chapter
    )

    logger.info("embedding + indexing %d children into Qdrant ...", len(children))
    indexed = await index_chunks(children, embedder=embedder, store=store)
    stats["indexed"] = indexed

    sections: list[dict] = []
    seen: dict[str, list[str]] = {}
    order: list[str] = []
    for child in children:
        path = child.section_path or "introduction"
        if path not in seen:
            seen[path] = []
            order.append(path)
        seen[path].append(child.chunk_id)
    for path in order:
        sections.append({"path": path, "chunk_ids": seen[path]})

    graph = build_dag_from_sections(sections, chapter_title=args.chapter or title)
    stats["concepts"] = len(graph.nodes)
    stats["edges"] = len(graph.edges)
    stats["boss_nodes"] = sum(
        1 for n in graph.nodes.values() if n.node_type == "BOSS"
    )

    logger.info(
        "graph: %d concepts, %d edges, %d BOSS",
        stats["concepts"],
        stats["edges"],
        stats["boss_nodes"],
    )
    print(json.dumps(stats, indent=2, ensure_ascii=False) if args.json else stats)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
