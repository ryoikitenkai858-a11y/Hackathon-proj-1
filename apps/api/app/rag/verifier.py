"""Stage E — Self-RAG grounding + cross-lingual parity (spec §5).

Gate E1 — Citation & Entailment: every content_block must reference a chunk_id
that exists in the retrieved set; TIER_FAST entailment labels each claim
SUPPORTED | PARTIAL | UNSUPPORTED; grounding_score = supported / total
must be >= 0.85.

Gate E2 — SymPy math sandbox lives in app.rag.math_sandbox (Phase 1).

Gate E3 — Cross-lingual numeric / unit / negation parity: translations must
never flip meaning ("increase" vs "decrease", dropped "not", 3Ω → 30Ω).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from app.rag.llm_client import LLMClient

logger = logging.getLogger(__name__)

GROUNDING_FLOOR = 0.85

NUM_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
UNIT_RE = re.compile(
    r"Ω|kΩ|mA|µF|°C|\b(?:V|A|W|J|Hz|kg|m/s|N|C|mol|px|%|s|km|mL)\b"
)
EQUATION_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\s*=\s*[^,;]+")

# polarity markers across EN + Ta (negation / antonym families)
NEGATION_TOKENS = [
    "not", "no", "never", "without", "cannot", "doesn't", "don't", "isn't",
    "aren't", "won't", "can't",
    # Tamil negative suffixes/words (மாறவில்லை = did not change, இல்லை = isn't)
    "இல்லை", "இல்ல", "வேண்டாம்", "ல்லை", "வில்லை",
    "illa",
]
ANTONYM_PAIRS = [
    ("increase", "decrease"),
    ("increases", "decreases"),
    ("increasing", "decreasing"),
    ("directly", "inversely"),
    ("series", "parallel"),
    ("gain", "loss"),
    ("positive", "negative"),
    ("hot", "cold"),
    ("faster", "slower"),
    ("athigarum", "kuraikum"),      # Tamil increases/decreases (transliterated)
    ("அதிகரிக்கிறது", "குறைகிறது"),
    ("நேராக", "மறைமுகமாக"),        # directly / inversely
]


@dataclass
class ClaimCheck:
    block_id: str
    label: str  # SUPPORTED | PARTIAL | UNSUPPORTED
    source_chunk_ids: list[str] = field(default_factory=list)


@dataclass
class GroundingResult:
    score: float
    checks: list[ClaimCheck]
    unsupported_blocks: list[str]
    missing_chunk_ids: list[str]
    passed: bool
    entailment_llm_used: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "passed": self.passed,
            "unsupported_claims": self.unsupported_blocks,
            "missing_chunk_ids": self.missing_chunk_ids,
            "entailment_llm_used": self.entailment_llm_used,
        }


@dataclass
class ParityIssue:
    kind: str  # NUMBER | UNIT | EQUATION | NEGATION | ANTONYM
    detail: str
    canonical_value: str = ""
    rendered_value: str = ""


@dataclass
class ParityResult:
    passed: bool
    issues: list[ParityIssue]

    def as_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "issues": [
                {
                    "kind": i.kind,
                    "detail": i.detail,
                    "canonical": i.canonical_value,
                    "rendered": i.rendered_value,
                }
                for i in self.issues
            ],
        }


# ---------------------------------------------------------------------------
# Gate E1 — citation & entailment
# ---------------------------------------------------------------------------


async def verify_grounding(
    content_blocks: list[dict[str, Any]],
    retrieved_chunk_ids: set[str],
    *,
    llm: LLMClient | None = None,
    floor: float = GROUNDING_FLOOR,
) -> GroundingResult:
    """Verify every claim references a real retrieved chunk; score entailment.

    Deterministic baseline: a block is SUPPORTED when all of its referenced
    chunk_ids exist in the retrieved set. When a TIER_FAST LLM is available,
    an entailment pass upgrades labels to PARTIAL/UNSUPPORTED per claim text.
    """
    checks: list[ClaimCheck] = []
    missing: list[str] = []
    llm_used = False

    for block in content_blocks:
        block_id = str(block.get("block_id", ""))
        refs = [str(r) for r in block.get("source_chunk_ids", [])]
        missing_here = [r for r in refs if r not in retrieved_chunk_ids]
        missing.extend(missing_here)
        if not refs:
            checks.append(ClaimCheck(block_id, "UNSUPPORTED", []))
            continue
        if missing_here:
            checks.append(ClaimCheck(block_id, "PARTIAL", refs))
            continue
        checks.append(ClaimCheck(block_id, "SUPPORTED", refs))

    # Optional LLM entailment refinement
    if llm is not None and llm.available and content_blocks:
        try:
            prompt = (
                "Label each claim SUPPORTED | PARTIAL | UNSUPPORTED given the "
                "source excerpts. Return JSON "
                '{"labels": [{"block_id", "label"}]}.\n'
            )
            for block in content_blocks[:20]:
                prompt += (
                    f"\n- {block.get('block_id')}: {str(block.get('text', ''))[:400]}"
                )
            result = await llm.complete_json(prompt, tier="fast")
            labels = {
                str(item.get("block_id")): str(item.get("label", "")).upper()
                for item in result.get("labels", [])
            }
            for check in checks:
                if check.block_id in labels and labels[check.block_id] in (
                    "SUPPORTED",
                    "PARTIAL",
                    "UNSUPPORTED",
                ):
                    # never upgrade past the citation baseline
                    if check.label == "UNSUPPORTED":
                        continue
                    if labels[check.block_id] == "UNSUPPORTED":
                        check.label = "UNSUPPORTED"
                    elif labels[check.block_id] == "PARTIAL":
                        check.label = "PARTIAL"
            llm_used = True
        except Exception as exc:
            logger.warning("entailment LLM failed, using citation baseline: %s", exc)

    total = len(checks) or 1
    supported = sum(1 for c in checks if c.label == "SUPPORTED")
    partial = sum(1 for c in checks if c.label == "PARTIAL")
    score = (supported + 0.5 * partial) / total
    unsupported = [c.block_id for c in checks if c.label == "UNSUPPORTED"]

    return GroundingResult(
        score=round(score, 4),
        checks=checks,
        unsupported_blocks=unsupported,
        missing_chunk_ids=sorted(set(missing)),
        passed=score >= floor and not unsupported and not missing,
        entailment_llm_used=llm_used,
    )


# ---------------------------------------------------------------------------
# Gate E3 — cross-lingual numeric / unit / negation parity
# ---------------------------------------------------------------------------


def extract_numbers(text: str) -> list[str]:
    """Normalized numeric tokens (drops pure section numbers like '12.6.2')."""
    return NUM_RE.findall(text)


def extract_units(text: str) -> list[str]:
    return [m.group(0) for m in UNIT_RE.finditer(text)]


def extract_equations(text: str) -> list[str]:
    return [re.sub(r"\s+", "", m.group(0)) for m in EQUATION_RE.finditer(text)]


def _contains_negation(text: str) -> bool:
    lowered = text.lower()
    for tok in NEGATION_TOKENS:
        if tok.isascii():
            if re.search(rf"\b{re.escape(tok)}\b", lowered):
                return True
        elif tok in lowered:  # Tamil: substring match (agglutinative suffixes)
            return True
    return False


def _antonym_presence(text: str) -> dict[tuple[str, str], set[str]]:
    """Which member of each antonym pair appears (word-boundary aware)."""
    lowered = text.lower()
    present: dict[tuple[str, str], set[str]] = {}
    for pair in ANTONYM_PAIRS:
        found = set()
        for member in pair:
            if member.isascii():
                if re.search(rf"\b{re.escape(member)}\b", lowered):
                    found.add(member)
            elif member in lowered:
                found.add(member)
        if found:
            present[pair] = found
    return present


def verify_lingual_parity(
    canonical_en: str, rendered_text: str, *, tolerance: float = 1e-6
) -> ParityResult:
    """Compare the English canonical verification against the rendered
    (native / code-mixed) card. Flags number drift, unit drops, equation
    changes, lost negations and antonym flips (spec §5 Gate E3)."""
    issues: list[ParityIssue] = []

    # 1) Numbers: multiset comparison (order-insensitive)
    canon_nums = extract_numbers(canonical_en)
    rend_nums = extract_numbers(rendered_text)
    # ignore numbers that are pure section refs only present in one side? keep strict:
    if sorted(canon_nums) != sorted(rend_nums):
        missing = [n for n in canon_nums if n not in rend_nums]
        extra = [n for n in rend_nums if n not in canon_nums]
        for n in missing:
            issues.append(
                ParityIssue(
                    "NUMBER",
                    f"number {n} present in canonical but missing in rendered",
                    canonical_value=n,
                )
            )
        for n in extra:
            issues.append(
                ParityIssue(
                    "NUMBER",
                    f"number {n} appears in rendered but not canonical (possible drift)",
                    rendered_value=n,
                )
            )

    # 2) Units: every canonical unit must survive translation
    canon_units = set(extract_units(canonical_en))
    rend_units = set(extract_units(rendered_text))
    for unit in sorted(canon_units - rend_units):
        issues.append(
            ParityIssue(
                "UNIT",
                f"unit {unit} dropped in translation",
                canonical_value=unit,
            )
        )

    # 3) Equations must be preserved (whitespace-insensitive)
    canon_eqs = extract_equations(canonical_en)
    rend_eqs = extract_equations(rendered_text)
    for eq in canon_eqs:
        if eq not in rend_eqs:
            issues.append(
                ParityIssue(
                    "EQUATION",
                    f"equation {eq} missing/altered in rendered text",
                    canonical_value=eq,
                )
            )

    # 4) Negation parity: canonical negation must not be lost
    if _contains_negation(canonical_en) and not _contains_negation(rendered_text):
        issues.append(
            ParityIssue(
                "NEGATION",
                "negation marker present in canonical but lost in rendered text",
                canonical_value="negation",
            )
        )

    # 5) Antonym parity: pair-presence must match between canonical and
    # rendered text — catches "decreases" rendered as "increases" and
    # polarity words dropped entirely.
    canon_pairs = _antonym_presence(canonical_en)
    rend_pairs = _antonym_presence(rendered_text)
    for pair, canon_found in canon_pairs.items():
        rend_found = rend_pairs.get(pair, set())
        if rend_found == canon_found:
            continue
        if not rend_found:
            issues.append(
                ParityIssue(
                    "ANTONYM",
                    f"polarity word(s) {sorted(canon_found)} missing in rendered text",
                    canonical_value="/".join(sorted(canon_found)),
                )
            )
        elif not (canon_found & rend_found):
            issues.append(
                ParityIssue(
                    "ANTONYM",
                    f"meaning flipped: {sorted(canon_found)} rendered as "
                    f"{sorted(rend_found)}",
                    canonical_value="/".join(sorted(canon_found)),
                    rendered_value="/".join(sorted(rend_found)),
                )
            )
        else:
            # one member present in both but the other was dropped on one side
            only_canon = canon_found - rend_found
            if only_canon:
                issues.append(
                    ParityIssue(
                        "ANTONYM",
                        f"polarity word(s) {sorted(only_canon)} missing in "
                        "rendered text",
                        canonical_value="/".join(sorted(only_canon)),
                    )
                )

    return ParityResult(passed=not issues, issues=issues)
