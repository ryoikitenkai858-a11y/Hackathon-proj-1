"""Stage D — Corrective RAG (CRAG) gate + trusted academic web fallback.

Verdicts (spec §5 Stage D):
  CORRECT   top >= 0.72 and >= 2 chunks >= 0.55  → local textbook only
  AMBIGUOUS 0.45 <= top < 0.72                   → rewrite + merge with web
  INCORRECT top < 0.45                           → Tavily academic allowlist
  If even trusted web yields nothing >= 0.45 → INSUFFICIENT_VERIFIED_SOURCES
  (never hallucinate — prompt the user to upload their PDF).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from app.config import settings

logger = logging.getLogger(__name__)

CORRECT_THRESHOLD = 0.72
STRONG_CHUNK_THRESHOLD = 0.55
AMBIGUOUS_FLOOR = 0.45

TRUSTED_DOMAINS: list[str] = [
    "ncert.nic.in",
    "epathshala.nic.in",
    "diksha.gov.in",
    "nptel.ac.in",
    "swayam.gov.in",
    "khanacademy.org",
    "openstax.org",
    "ocw.mit.edu",
    "libretexts.org",
    "brilliant.org",
    "geeksforgeeks.org",
    "mdn.mozilla.org",
    "docs.python.org",
    "en.wikipedia.org",
    "who.int",
]

WEB_CHUNK_TOKENS = 250


@dataclass
class WebChunk:
    url: str
    domain: str
    text: str
    score: float = 0.0
    source_tier: str = "VERIFIED_WEB"
    retrieved_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass
class CragResult:
    verdict: str  # CORRECT | AMBIGUOUS | INCORRECT | INSUFFICIENT_VERIFIED_SOURCES
    use_local: bool = True
    web_fallback: bool = False
    web_chunks: list[WebChunk] = field(default_factory=list)
    reason: str = ""


def grade_retrieval(top_score: float, scores: list[float]) -> str:
    """Pure-function CRAG verdict from reranker scores (spec thresholds)."""
    strong = sum(1 for s in scores if s >= STRONG_CHUNK_THRESHOLD)
    if top_score >= CORRECT_THRESHOLD and strong >= 2:
        return "CORRECT"
    if top_score >= AMBIGUOUS_FLOOR:
        return "AMBIGUOUS"
    return "INCORRECT"


def is_trusted_domain(url_or_domain: str) -> bool:
    """Suffix-based allowlist match (www. and subdomains allowed)."""
    if "://" in url_or_domain:
        netloc = urlparse(url_or_domain).netloc
    else:
        netloc = url_or_domain
    domain = netloc.lower().split(":")[0]
    if domain.startswith("www."):
        domain = domain[4:]
    for allowed in TRUSTED_DOMAINS:
        if domain == allowed or domain.endswith("." + allowed):
            return True
    return False


def split_web_chunks(text: str, max_tokens: int = WEB_CHUNK_TOKENS) -> list[str]:
    """Split a web result into ~250-token chunks along paragraphs."""
    import math

    approx = max_tokens * 4
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    chunks: list[str] = []
    buf = ""
    for para in paragraphs:
        if buf and len(buf) + len(para) + 1 > approx:
            chunks.append(buf)
            buf = para
        else:
            buf = f"{buf}\n{para}".strip()
    if buf:
        chunks.append(buf)
    return chunks


async def tavily_search(
    query: str, *, max_results: int = 8, api_key: str | None = None
) -> list[dict[str, Any]]:
    """Tavily search constrained to the academic allowlist (spec §5 D).

    Returns [] with a warning when TAVILY_API_KEY is unset (graceful degrade).
    """
    key = api_key if api_key is not None else settings.tavily_api_key
    if not key:
        logger.warning(
            "TAVILY_API_KEY unset — trusted web fallback unavailable; "
            "returning INSUFFICIENT_VERIFIED_SOURCES instead of hallucinating"
        )
        return []
    try:
        from tavily import TavilyClient  # type: ignore
    except ImportError:
        logger.warning("tavily-python not installed — web fallback unavailable")
        return []

    client = TavilyClient(api_key=key)
    response = client.search(
        query=query,
        search_depth="advanced",
        max_results=max_results,
        include_domains=TRUSTED_DOMAINS,  # hard allowlist at the API level
    )
    return list(response.get("results", []))


def to_web_chunks(results: list[dict[str, Any]]) -> list[WebChunk]:
    """Convert Tavily results into verified chunks; drop non-allowlisted
    domains defense-in-depth even if the API filter was bypassed."""
    chunks: list[WebChunk] = []
    for result in results:
        url = str(result.get("url", ""))
        if not url or not is_trusted_domain(url):
            if url:
                logger.warning("dropping non-allowlisted domain: %s", url)
            continue
        domain = urlparse(url).netloc.lower().removeprefix("www.")
        content = str(result.get("content", "")).strip()
        for piece in split_web_chunks(content):
            chunks.append(WebChunk(url=url, domain=domain, text=piece))
    return chunks


async def crag_gate(
    *,
    top_score: float,
    scores: list[float],
    query_text: str,
    rerank_fn=None,
) -> CragResult:
    """Apply the CRAG verdict; on AMBIGUOUS/INCORRECT run trusted web search.

    `rerank_fn(query, texts) -> list[float]` scores web chunks against the
    query (defaults to the deterministic lexical reranker).
    """
    verdict = grade_retrieval(top_score, scores)

    if verdict == "CORRECT":
        return CragResult(
            verdict="CORRECT",
            use_local=True,
            web_fallback=False,
            reason=f"top={top_score:.3f} >= {CORRECT_THRESHOLD} with >=2 strong chunks",
        )

    # AMBIGUOUS or INCORRECT → targeted trusted web search
    results = await tavily_search(query_text)
    web_chunks = to_web_chunks(results)

    if web_chunks:
        from app.rag.reranker import LexicalReranker

        rr = rerank_fn if rerank_fn is not None else LexicalReranker().score
        scored = await rr(query_text, [c.text for c in web_chunks])
        for chunk, s in zip(web_chunks, scored):
            chunk.score = float(min(max(s, 0.0), 1.0))
        web_chunks = [c for c in web_chunks if c.score >= AMBIGUOUS_FLOOR]
        web_chunks.sort(key=lambda c: -c.score)

    if not web_chunks:
        if verdict == "INCORRECT":
            return CragResult(
                verdict="INSUFFICIENT_VERIFIED_SOURCES",
                use_local=False,
                web_fallback=False,
                reason=(
                    "retrieval below 0.45 and no trusted web chunk >= 0.45 — "
                    "ask the learner to upload their syllabus/PDF"
                ),
            )
        # AMBIGUOUS with no usable web results: keep local chunks, no fabrication
        return CragResult(
            verdict="AMBIGUOUS",
            use_local=True,
            web_fallback=False,
            reason="ambiguous local retrieval; trusted web search added no usable chunk",
        )

    if verdict == "INCORRECT":
        return CragResult(
            verdict="INCORRECT",
            use_local=False,
            web_fallback=True,
            web_chunks=web_chunks,
            reason=f"local retrieval failed; {len(web_chunks)} verified web chunk(s)",
        )

    return CragResult(
        verdict="AMBIGUOUS",
        use_local=True,
        web_fallback=True,
        web_chunks=web_chunks,
        reason=f"merged {len(web_chunks)} trusted web chunk(s) with textbook",
    )
