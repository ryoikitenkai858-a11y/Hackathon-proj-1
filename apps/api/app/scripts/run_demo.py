"""Local demo runner — boots the API with the explicit local-dev twins
(`REPOSITORY=memory`, `VECTOR_STORE=memory`, `EMBEDDING_PROVIDER=testing`)
and seeds the real electricity corpus passages so quest retrieval works
end-to-end without Qdrant.

Usage:
    python -m app.scripts.run_demo [--port 8000]

Nothing here fakes AI output: corpus text is real explanatory content, and
generation degrades honestly (NullLLM → extractive fallback cards) when no
LLM key is configured.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import uuid

DEMO_CHUNKS = [
    {
        "text": (
            "In a parallel circuit the potential difference across each "
            "resistor is the same while the current splits between branches. "
            "The equivalent resistance obeys 1/Rp = 1/R1 + 1/R2, so two "
            "6 ohm resistors in parallel give 3 ohm total."
        ),
        "page_number": 213,
        "section_path": "12.6 Resistors in Parallel",
        "bbox": [0.12, 0.31, 0.88, 0.47],
    },
    {
        "text": (
            "Ohm's law states V = I R at constant temperature. Resistance "
            "measures how strongly a conductor opposes current flow and is "
            "measured in ohm; a 6 ohm resistor across a 12 V cell draws 2 A."
        ),
        "page_number": 210,
        "section_path": "12.2 Electric Current and Ohm's Law",
        "bbox": [0.10, 0.22, 0.90, 0.38],
    },
    {
        "text": (
            "In a series circuit the same current flows through every "
            "component and resistances add directly: Rs = R1 + R2. Two "
            "6 ohm resistors in series therefore give 12 ohm total, unlike "
            "the parallel case where the equivalent resistance falls."
        ),
        "page_number": 212,
        "section_path": "12.5 Resistors in Series",
        "bbox": [0.12, 0.55, 0.88, 0.70],
    },
]


async def seed() -> None:
    from app.deps import get_embedder, get_vector_store
    from app.rag.vector_store import ChunkPayload

    store = get_vector_store()
    embedder = get_embedder()
    texts = [c["text"] for c in DEMO_CHUNKS]
    vectors = await embedder.embed_documents(texts)
    points = [
        (
            str(uuid.uuid4()),
            vec,
            ChunkPayload(
                doc_id="demo-ncert-ch12",
                parent_id=f"parent-{i}",
                page_number=chunk["page_number"],
                bbox=chunk["bbox"],
                text=chunk["text"],
                section_path=chunk["section_path"],
            ),
        )
        for i, (chunk, vec) in enumerate(zip(DEMO_CHUNKS, vectors))
    ]
    await store.upsert(points)
    print(f"DEMO_SEEDED {len(points)} chunks")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    # Explicit local-dev twins (warned in logs — never silent).
    os.environ.setdefault("REPOSITORY", "memory")
    os.environ.setdefault("VECTOR_STORE", "memory")
    os.environ.setdefault("EMBEDDING_PROVIDER", "testing")

    import uvicorn

    from app.main import app  # noqa: E402  (env must be set first)

    # Seed the in-process store before serving — same singleton uvicorn serves.
    asyncio.run(seed())
    uvicorn.run(app, host="0.0.0.0", port=args.port)


if __name__ == "__main__":
    main()
