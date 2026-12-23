"""Hybrid vector store: Qdrant (live) + in-memory implementation (tests).

Collection `vidyaquest_chunks` with named vectors {dense, sparse} and payload
fields: doc_id, parent_id, subject, chapter, concept_id, page_number, bbox,
element_type, bloom_level, language (spec §8.2).
"""
from __future__ import annotations

import logging
import math
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from app.config import settings
from app.rag.embeddings import EmbeddedText, SparseVector

logger = logging.getLogger(__name__)

COLLECTION = "vidyaquest_chunks"


@dataclass
class ChunkPayload:
    """Indexed payload attached to every child chunk point."""

    doc_id: str
    parent_id: str
    subject: str = ""
    chapter: str = ""
    concept_id: str = ""
    page_number: int = 0
    bbox: list[float] = field(default_factory=list)  # [x1,y1,x2,y2] normalized
    element_type: str = "text"
    bloom_level: str = "Understand"
    language: str = "en"
    text: str = ""
    section_path: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "doc_id": self.doc_id,
            "parent_id": self.parent_id,
            "subject": self.subject,
            "chapter": self.chapter,
            "concept_id": self.concept_id,
            "page_number": self.page_number,
            "bbox": self.bbox,
            "element_type": self.element_type,
            "bloom_level": self.bloom_level,
            "language": self.language,
            "text": self.text,
            "section_path": self.section_path,
        }


@dataclass
class ScoredPoint:
    id: str
    score: float
    payload: dict[str, Any]


@runtime_checkable
class VectorStore(Protocol):
    async def ensure_collection(self) -> None: ...

    async def upsert(
        self, points: list[tuple[str, EmbeddedText, ChunkPayload]]
    ) -> None: ...

    async def search_dense(
        self, vector: list[float], top_k: int = 20, concept_ids: list[str] | None = None
    ) -> list[ScoredPoint]: ...

    async def search_sparse(
        self, sparse: SparseVector, top_k: int = 20, concept_ids: list[str] | None = None
    ) -> list[ScoredPoint]: ...

    async def get_by_ids(self, ids: list[str]) -> list[ScoredPoint]: ...


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _cosine(a: list[float], b: list[float]) -> float:
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return _dot(a, b) / (na * nb)


def _sparse_dot(a: SparseVector, b: SparseVector) -> float:
    b_map = dict(zip(b.indices, b.values))
    return sum(v * b_map.get(i, 0.0) for i, v in zip(a.indices, a.values))


class InMemoryVectorStore:
    """Deterministic in-process store for unit tests (same interface)."""

    def __init__(self) -> None:
        self._points: dict[str, tuple[EmbeddedText, ChunkPayload]] = {}

    async def ensure_collection(self) -> None:
        return None

    async def upsert(
        self, points: list[tuple[str, EmbeddedText, ChunkPayload]]
    ) -> None:
        for pid, emb, payload in points:
            self._points[pid] = (emb, payload)

    async def search_dense(
        self, vector: list[float], top_k: int = 20, concept_ids: list[str] | None = None
    ) -> list[ScoredPoint]:
        scored = []
        for pid, (emb, payload) in self._points.items():
            if concept_ids is not None and payload.concept_id not in concept_ids:
                continue
            scored.append(ScoredPoint(pid, _cosine(vector, emb.dense), payload.as_dict()))
        scored.sort(key=lambda p: (-p.score, p.id))
        return scored[:top_k]

    async def search_sparse(
        self, sparse: SparseVector, top_k: int = 20, concept_ids: list[str] | None = None
    ) -> list[ScoredPoint]:
        scored = []
        for pid, (emb, payload) in self._points.items():
            if concept_ids is not None and payload.concept_id not in concept_ids:
                continue
            scored.append(
                ScoredPoint(pid, _sparse_dot(sparse, emb.sparse), payload.as_dict())
            )
        scored.sort(key=lambda p: (-p.score, p.id))
        return scored[:top_k]

    async def get_by_ids(self, ids: list[str]) -> list[ScoredPoint]:
        out = []
        for pid in ids:
            emb_payload = self._points.get(pid)
            if emb_payload is not None:
                out.append(ScoredPoint(pid, 0.0, emb_payload[1].as_dict()))
        return out

    # test helper
    def __len__(self) -> int:
        return len(self._points)


class QdrantVectorStore:
    """Async Qdrant client (live path). qdrant-client imported lazily."""

    def __init__(
        self,
        url: str | None = None,
        api_key: str | None = None,
        collection: str = COLLECTION,
    ):
        self._url = url or settings.qdrant_url
        self._api_key = api_key if api_key is not None else settings.qdrant_api_key
        self._collection = collection
        self._client = None

    def _get_client(self):
        if self._client is None:
            try:
                from qdrant_client import QdrantClient  # type: ignore
            except ImportError as exc:
                raise RuntimeError(
                    "qdrant-client is required for the live vector store "
                    "(pip install qdrant-client)"
                ) from exc
            kwargs: dict[str, Any] = {"url": self._url}
            if self._api_key:
                kwargs["api_key"] = self._api_key
            self._client = QdrantClient(**kwargs)
        return self._client

    async def ensure_collection(self) -> None:
        from qdrant_client import models  # type: ignore

        client = self._get_client()
        if not client.collection_exists(self._collection):
            client.create_collection(
                collection_name=self._collection,
                vectors_config={
                    "dense": models.VectorParams(
                        size=1024, distance=models.Distance.COSINE
                    )
                },
                sparse_vectors_config={
                    "sparse": models.SparseVectorParams(modifier=models.Modifier.NONE)
                },
            )
            logger.info("created Qdrant collection %s", self._collection)

    async def upsert(
        self, points: list[tuple[str, EmbeddedText, ChunkPayload]]
    ) -> None:
        from qdrant_client import models  # type: ignore

        client = self._get_client()
        qpoints = []
        for pid, emb, payload in points:
            qpoints.append(
                models.PointStruct(
                    id=pid if _is_uuid(pid) else str(uuid.uuid5(uuid.NAMESPACE_URL, pid)),
                    vector={
                        "dense": emb.dense,
                        "sparse": models.SparseVector(
                            indices=emb.sparse.indices, values=emb.sparse.values
                        ),
                    },
                    payload={**payload.as_dict(), "point_key": pid},
                )
            )
        client.upsert(collection_name=self._collection, points=qpoints, wait=True)

    async def search_dense(
        self, vector: list[float], top_k: int = 20, concept_ids: list[str] | None = None
    ) -> list[ScoredPoint]:
        from qdrant_client import models  # type: ignore

        client = self._get_client()
        qfilter = _concept_filter(concept_ids)
        hits = client.query_points(
            collection_name=self._collection,
            query=vector,
            using="dense",
            limit=top_k,
            query_filter=qfilter,
            with_payload=True,
        ).points
        return [
            ScoredPoint(str(h.id), float(h.score), dict(h.payload or {})) for h in hits
        ]

    async def search_sparse(
        self, sparse: SparseVector, top_k: int = 20, concept_ids: list[str] | None = None
    ) -> list[ScoredPoint]:
        from qdrant_client import models  # type: ignore

        client = self._get_client()
        qfilter = _concept_filter(concept_ids)
        hits = client.query_points(
            collection_name=self._collection,
            query=models.SparseVector(indices=sparse.indices, values=sparse.values),
            using="sparse",
            limit=top_k,
            query_filter=qfilter,
            with_payload=True,
        ).points
        return [
            ScoredPoint(str(h.id), float(h.score), dict(h.payload or {})) for h in hits
        ]

    async def get_by_ids(self, ids: list[str]) -> list[ScoredPoint]:
        client = self._get_client()
        points = client.retrieve(
            collection_name=self._collection,
            ids=ids,
            with_payload=True,
        )
        return [
            ScoredPoint(str(p.id), 0.0, dict(p.payload or {})) for p in points
        ]


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _concept_filter(concept_ids: list[str] | None):
    from qdrant_client import models  # type: ignore

    if not concept_ids:
        return None
    return models.Filter(
        must=[
            models.FieldCondition(
                key="concept_id",
                match=models.MatchAny(any=concept_ids),
            )
        ]
    )
