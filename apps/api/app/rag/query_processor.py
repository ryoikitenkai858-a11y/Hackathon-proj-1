"""Stage B — online query understanding & expansion (spec §5).

Input may be English, Tamil script, Hinglish/Tanglish, or noisy ASR text.
Output: dual query (native + canonical English) + extracted symbols + optional
HyDE snippet + prerequisite scope boost. Target < 300 ms with TIER_FAST LLM;
deterministic fallback keeps the pipeline honest when no key is set.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from app.rag.llm_client import LLMClient

logger = logging.getLogger(__name__)

TAMIL_RANGE = re.compile(r"[஀-௿]")
DEVANAGARI_RANGE = re.compile(r"[ऀ-ॿ]")
LATIN_RE = re.compile(r"[a-zA-Z]")

# Romanized (Tanglish) Tamil function/content words → detects code-mix
# even when the learner types Tamil in Latin script.
ROMANIZED_TA = {
    "enna", "aagum", "aagum", "irukku", "irukkum", "laa", "laye", "theva",
    "sollu", "pannu", "venum", "illa", "romba", "nalla", "epadi", "inga",
    "anga", "theriyum", "puriyudhu", "padam", "vaanga", "sei", "seiyya",
}

# Common Tanglish/ASR noise → cleaned token (minimal deterministic lexicon)
ASR_FIXES = {
    "oms": "ohms",
    "om": "ohm",
    "resistens": "resistance",
    "resistence": "resistance",
    "voltagee": "voltage",
    "aagum": "",
    "enna": "",
    "na": "",
    "laa": "",
    "laye": "",
    "theva": "",
    "irukku": "",
    "irukum": "",
}

SYMBOL_RE = re.compile(
    r"("
    r"[A-Za-z_][A-Za-z0-9_]*\s*=\s*[^,;()\s]+"          # V=IR
    r"|1\s*/\s*R[_a-z]*"                                  # 1/Rp
    r"|\b(?:R_eq|R_p|R_s|V=IR|Ohm's law|ohm)\b"
    r"|\d+\s*(?:Ω|ohm|ohms|V|A|W|Hz|kg|mA|kΩ)"
    r"|\bO\(\s*n(?:\s*log\s*n)?\s*\))",
    re.IGNORECASE,
)

GOAL_OR_VAGUE_HINTS = re.compile(
    r"\b(help me learn|teach me|i want to learn|goal|syllabus|chapter|whole|complete)\b",
    re.IGNORECASE,
)


@dataclass
class ProcessedQuery:
    raw: str
    lang: str  # en | ta | hi | code_mix_ta_en | code_mix_hi_en | ...
    native_query: str
    canonical_en_query: str
    extracted_symbols: list[str] = field(default_factory=list)
    hyde_snippet: str | None = None
    query_type: str = "TOPICAL"  # TOPICAL | GOAL_OR_VAGUE
    concept_scope: list[str] = field(default_factory=list)
    fallback_used: bool = False


def detect_language(text: str) -> str:
    has_tamil = bool(TAMIL_RANGE.search(text))
    has_devanagari = bool(DEVANAGARI_RANGE.search(text))
    has_latin = bool(LATIN_RE.search(text))
    words = set(re.findall(r"[a-zA-Z']+", text.lower()))
    romanized_ta = bool(words & ROMANIZED_TA)
    if has_tamil and has_latin:
        return "code_mix_ta_en"
    if has_devanagari and has_latin:
        return "code_mix_hi_en"
    if has_tamil:
        return "ta"
    if has_devanagari:
        return "hi"
    if romanized_ta and has_latin:
        return "code_mix_ta_en"  # Tanglish typed in Latin script
    return "en"


def normalize_asr(text: str) -> str:
    """Clean phonetic ASR noise deterministically (spec §5 B1)."""
    tokens = re.findall(r"[\w'=/]+", text.lower())
    cleaned = [ASR_FIXES.get(t, t) for t in tokens]
    cleaned = [t for t in cleaned if t]
    return " ".join(cleaned)


def extract_symbols(text: str) -> list[str]:
    seen: list[str] = []
    for m in SYMBOL_RE.finditer(text):
        sym = re.sub(r"\s+", "", m.group(0)).strip()
        if sym and sym.lower() not in {s.lower() for s in seen}:
            seen.append(sym)
    return seen


def _looks_vague(text: str) -> bool:
    if GOAL_OR_VAGUE_HINTS.search(text):
        return True
    return len(text.split()) <= 3


async def process_query(
    raw: str,
    *,
    llm: LLMClient | None = None,
    concept_id: str | None = None,
    predecessor_ids: list[str] | None = None,
) -> ProcessedQuery:
    """Dual-query rewrite + symbol extraction + HyDE (spec §5 Stage B)."""
    lang = detect_language(raw)
    cleaned = normalize_asr(raw)
    symbols = extract_symbols(raw)
    query_type = "GOAL_OR_VAGUE" if _looks_vague(raw) else "TOPICAL"

    native = cleaned
    canonical = cleaned
    hyde: str | None = None
    fallback = True

    if llm is not None and llm.available:
        try:
            result = await llm.complete_json(
                "Clean and rewrite this learner query for academic retrieval.\n"
                f"Detected language: {lang}\nRaw: {raw}\nCleaned: {cleaned}\n"
                'Return JSON {"native_query", "canonical_en_query", '
                '"extracted_symbols": [...]} '
                "(canonical_en_query = crisp English technical query; "
                "keep Tamil in native_query).",
                tier="fast",
            )
            native = str(result.get("native_query") or cleaned)
            canonical = str(result.get("canonical_en_query") or cleaned)
            llm_symbols = result.get("extracted_symbols") or []
            symbols = list(dict.fromkeys([*symbols, *[str(s) for s in llm_symbols]]))
            fallback = False
        except Exception as exc:
            logger.warning("query rewrite LLM failed, using deterministic: %s", exc)

    if query_type == "GOAL_OR_VAGUE" and llm is not None and llm.available and not fallback:
        try:
            result = await llm.complete_json(
                "Write a 2-sentence hypothetical textbook paragraph that would answer "
                f"this vague learning goal: {raw}\n"
                'Return JSON {"hyde_snippet": "..."}',
                tier="fast",
            )
            hyde = str(result.get("hyde_snippet") or "") or None
        except Exception as exc:
            logger.warning("HyDE generation failed: %s", exc)

    scope: list[str] = []
    if concept_id:
        scope.append(concept_id)
    if predecessor_ids:
        scope.extend(predecessor_ids)

    return ProcessedQuery(
        raw=raw,
        lang=lang,
        native_query=native,
        canonical_en_query=canonical,
        extracted_symbols=symbols,
        hyde_snippet=hyde,
        query_type=query_type,
        concept_scope=list(dict.fromkeys(scope)),
        fallback_used=fallback,
    )
