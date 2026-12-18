"""Embedding providers — bge-m3 dense (1024-d) + lexical sparse (spec §4, §5 A4).

`BAAI/bge-m3` produces BOTH representations in 100+ languages, which is what
makes Tamil/Tanglish queries retrieve English NCERT chunks.

Providers:
  * `local_bgem3` — FlagEmbedding local model (primary, lazy import)
  * `tei`        — HuggingFace Text-Embeddings-Inference HTTP endpoint
  * `testing`    — deterministic hashing embedder FOR UNIT TESTS ONLY

No silent fake embeddings on the live path: if the model can't load, we raise
a clear error so operators fix the environment (spec §0 rule 2/3).
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

DENSE_DIM = 1024


@dataclass
class SparseVector:
    """Lexical sparse representation (indices, values) — Qdrant named vector."""

    indices: list[int]
    values: list[float]

    def as_dict(self) -> dict:
        return {"indices": self.indices, "values": self.values}


@dataclass
class EmbeddedText:
    dense: list[float]
    sparse: SparseVector


@runtime_checkable
class Embedder(Protocol):
    async def embed_documents(self, texts: list[str]) -> list[EmbeddedText]: ...

    async def embed_query(self, text: str) -> EmbeddedText: ...


_TOKEN_RE = re.compile(r"[a-z0-9ΩΩ]+(?:[=/][a-z0-9]+)?", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def _hash_token(token: str, dim: int = DENSE_DIM) -> int:
    digest = hashlib.md5(token.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % dim


def sparse_from_tokens(tokens: list[str], dim: int = 1 << 20) -> SparseVector:
    """Term-frequency sparse vector (stable hash → index), pure Python."""
    tf: dict[str, int] = {}
    for tok in tokens:
        tf[tok] = tf.get(tok, 0) + 1
    indices: list[int] = []
    values: list[float] = []
    for tok, count in sorted(tf.items()):
        idx = int.from_bytes(hashlib.md5(tok.encode()).digest()[:4], "big") % dim
        indices.append(idx)
        values.append(1.0 + math.log(count))
    # merge duplicate indices (rare hash collision)
    merged: dict[int, float] = {}
    for i, v in zip(indices, values):
        merged[i] = merged.get(i, 0.0) + v
    return SparseVector(indices=sorted(merged), values=[merged[i] for i in sorted(merged)])


class HashingEmbedder:
    """Deterministic token-hashing embedder — FOR UNIT TESTS ONLY.

    Similarity behaves like lexical overlap, which keeps pipeline tests
    honest without downloading model weights. Never selected via env config.
    """

    async def embed_documents(self, texts: list[str]) -> list[EmbeddedText]:
        return [self._embed_one(t) for t in texts]

    async def embed_query(self, text: str) -> EmbeddedText:
        return self._embed_one(text)

    def _embed_one(self, text: str) -> EmbeddedText:
        tokens = tokenize(text)
        dense = [0.0] * DENSE_DIM
        for tok in tokens:
            dense[_hash_token(tok)] += 1.0
        norm = math.sqrt(sum(v * v for v in dense)) or 1.0
        dense = [v / norm for v in dense]
        return EmbeddedText(dense=dense, sparse=sparse_from_tokens(tokens))


class BgeM3Embedder:
    """Local `BAAI/bge-m3` via FlagEmbedding: dense 1024-d + lexical sparse."""

    def __init__(self, model_name: str = "BAAI/bge-m3"):
        try:
            from FlagEmbedding import BGEM3FlagModel  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "EMBEDDING_PROVIDER=local_bgem3 requires `pip install FlagEmbedding`. "
                "Install it or set EMBEDDING_PROVIDER=tei."
            ) from exc
        self._model = BGEM3FlagModel(model_name, use_fp16=False)

    def _encode(self, texts: list[str]) -> list[EmbeddedText]:
        out = self._model.encode(
            texts,
            return_dense=True,
            return_sparse=True,
            return_colbert_vecs=False,
            batch_size=8,
        )
        results: list[EmbeddedText] = []
        for i in range(len(texts)):
            dense = list(out["dense_vecs"][i])
            norm = math.sqrt(sum(v * v for v in dense)) or 1.0
            dense = [v / norm for v in dense]
            sparse_dict = out["lexical_weights"][i]
            indices = sorted(int(k) for k in sparse_dict)
            values = [float(sparse_dict[str(k)] if str(k) in sparse_dict else sparse_dict[k])
                      for k in indices]
            results.append(EmbeddedText(dense=dense, sparse=SparseVector(indices, values)))
        return results

    async def embed_documents(self, texts: list[str]) -> list[EmbeddedText]:
        return self._encode(texts)

    async def embed_query(self, text: str) -> EmbeddedText:
        return self._encode([text])[0]


class TEIEmbedder:
    """HuggingFace Text-Embeddings-Inference HTTP endpoint (dense + sparse)."""

    def __init__(self, base_url: str, model_name: str, timeout_s: float = 30.0):
        self._base_url = base_url.rstrip("/")
        self._model_name = model_name
        self._timeout = timeout_s

    async def _post(self, texts: list[str]) -> list[dict]:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/embed",
                json={"model": self._model_name, "inputs": texts},
            )
            resp.raise_for_status()
            data = resp.json()
        return data if isinstance(data, list) else data.get("data", [])

    async def embed_documents(self, texts: list[str]) -> list[EmbeddedText]:
        rows = await self._post(texts)
        return [self._to_embedded(r) for r in rows]

    async def embed_query(self, text: str) -> EmbeddedText:
        return (await self.embed_documents([text]))[0]

    @staticmethod
    def _to_embedded(row: dict) -> EmbeddedText:
        dense = row.get("embedding") or row.get("dense") or []
        norm = math.sqrt(sum(v * v for v in dense)) or 1.0
        dense = [v / norm for v in dense]
        sparse = row.get("sparse") or {"indices": [], "values": []}
        return EmbeddedText(
            dense=dense,
            sparse=SparseVector(
                indices=[int(i) for i in sparse.get("indices", [])],
                values=[float(v) for v in sparse.get("values", [])],
            ),
        )


def get_embedder() -> Embedder:
    """Factory from settings. Raises clearly when a live provider is broken."""
    provider = settings.embedding_provider
    if provider == "local_bgem3":
        return BgeM3Embedder(settings.embedding_model)
    if provider == "tei":
        base = getattr(settings, "tei_base_url", "") or "http://localhost:8080"
        return TEIEmbedder(base, settings.embedding_model)
    if provider == "testing":
        logger.warning("EMBEDDING_PROVIDER=testing — unit-test embedder active")
        return HashingEmbedder()
    raise ValueError(f"unknown EMBEDDING_PROVIDER: {provider!r}")
