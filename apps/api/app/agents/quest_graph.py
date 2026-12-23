"""LangGraph cyclic quest-generation StateGraph — spec §7.

Topology (all verification gates run before a card may reach the learner):

  rewrite_query -> hybrid_retrieve -> rerank_and_hydrate -> crag_grade
    CORRECT   -> synthesize_quest
    AMBIGUOUS -> trusted_web_search -> merge_context -> synthesize_quest
    INCORRECT -> trusted_web_search -> (web? synthesize : return_insufficient)
  synthesize_quest -> verify_grounding -> verify_sympy -> verify_lingual_parity
    all pass            -> generate_tts_audio -> persist_quest -> END
    failed, retry < 2   -> synthesize_quest (with critique_feedback)
    failed, retry >= 2  -> fallback_safe_card (extractive, flagged) -> END

Never fabricates: no LLM key => status ERROR; verification failure after
retries => clearly-flagged extractive fallback card.
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agents import llm_router  # noqa: F401  (tier constants live here)
from app.rag.crag import (
    AMBIGUOUS_FLOOR,
    grade_retrieval,
    tavily_search,
    to_web_chunks,
)
from app.rag.math_sandbox import verify_mcq
from app.rag.query_processor import process_query
from app.rag.reranker import LexicalReranker, rerank_and_hydrate
from app.rag.retriever import HybridRetriever
from app.rag.verifier import verify_grounding, verify_lingual_parity

logger = logging.getLogger(__name__)

MAX_RETRIES = 2


class QuestGenState(TypedDict, total=False):
    user_id: str
    campaign_id: str
    node_id: str
    goal_text: str
    user_query: str
    learner_profile: dict[str, Any]
    rewritten_queries: dict[str, Any]
    retrieved_children: list[dict[str, Any]]
    parent_chunks: list[dict[str, Any]]
    crag_verdict: str
    web_chunks: list[dict[str, Any]]
    draft_quest: dict[str, Any] | None
    grounding_result: dict[str, Any]
    sympy_result: dict[str, Any]
    parity_result: dict[str, Any]
    retry_count: int
    critique_feedback: str
    trace_events: list[dict[str, Any]]
    final_quest: dict[str, Any] | None
    status: str  # OK | INSUFFICIENT_SOURCES | ERROR
    error_detail: str
    generation_latency_ms: int
    # internal scratch channels
    _rerank_top: float
    _rerank_scores: list[float]
    _audio_url: str | None


@dataclass
class QuestContext:
    """Injected collaborators for the graph (built per request)."""

    repo: Any
    embedder: Any
    store: Any
    llm: Any
    user_id: str = ""
    campaign_id: str = ""
    node_id: str = ""
    voice: Any | None = None
    reranker: Any = field(default_factory=LexicalReranker)
    started_at: float = field(default_factory=time.perf_counter)


def _trace(state: QuestGenState, step: str, detail: str = "") -> list[dict[str, Any]]:
    event = {
        "step": step,
        "ts": datetime.now(timezone.utc).isoformat(),
        "detail": detail,
    }
    return [*state.get("trace_events", []), event]


def _profile(state: QuestGenState) -> dict[str, Any]:
    return state.get("learner_profile") or {
        "lang": "ta",
        "code_mix_native_pct": 70,
        "modality": "TEXT",
        "chunk_level": "STANDARD",
        "focus_mode": False,
        "recent_misconceptions": [],
    }


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------


async def _rewrite_query(state: QuestGenState, ctx: QuestContext) -> QuestGenState:
    # prerequisite scope: 1-hop predecessors of the active node
    preds: list[str] = []
    if state.get("campaign_id") and state.get("node_id"):
        edges = await ctx.repo.list_edges(state["campaign_id"])
        preds = [
            e.source_node_id
            for e in edges
            if e.target_node_id == state["node_id"] and e.edge_type == "PREREQ"
        ]
    processed = await process_query(
        state.get("user_query", ""),
        llm=ctx.llm,
        concept_id=state.get("node_id"),
        predecessor_ids=preds,
    )
    return {
        "rewritten_queries": {
            "native": processed.native_query,
            "canonical_en": processed.canonical_en_query,
            "symbols": processed.extracted_symbols,
            "hyde": processed.hyde_snippet,
            "lang": processed.lang,
            "query_type": processed.query_type,
        },
        "trace_events": _trace(state, "rewriting", processed.lang),
    }


async def _hybrid_retrieve(state: QuestGenState, ctx: QuestContext) -> QuestGenState:
    from app.rag.query_processor import ProcessedQuery

    rq = state.get("rewritten_queries", {})
    query = ProcessedQuery(
        raw=state.get("user_query", ""),
        lang=rq.get("lang", "en"),
        native_query=rq.get("native", ""),
        canonical_en_query=rq.get("canonical_en", ""),
        extracted_symbols=list(rq.get("symbols", [])),
        hyde_snippet=rq.get("hyde"),
        query_type=rq.get("query_type", "TOPICAL"),
    )
    retriever = HybridRetriever(ctx.store, ctx.embedder)
    candidates, telemetry = await retriever.retrieve(query)
    return {
        "retrieved_children": [
            {"point_id": c.point_id, "rrf_score": c.rrf_score, "payload": c.payload}
            for c in candidates
        ],
        "trace_events": _trace(
            state,
            "retrieving",
            f"{len(candidates)} candidates in {telemetry.latency_ms}ms",
        ),
    }


async def _rerank_and_hydrate(
    state: QuestGenState, ctx: QuestContext
) -> QuestGenState:
    from app.rag.retriever import FusedCandidate

    rq = state.get("rewritten_queries", {})
    candidates = [
        FusedCandidate(
            point_id=c["point_id"], rrf_score=c["rrf_score"], payload=c["payload"]
        )
        for c in state.get("retrieved_children", [])
    ]
    reranked = await rerank_and_hydrate(
        rq.get("canonical_en", ""),
        candidates,
        reranker=ctx.reranker,
        parent_lookup=None,
        top_k=5,
    )
    return {
        "retrieved_children": [
            {
                "point_id": c.child_id,
                "score": c.score,
                "page_number": c.page_number,
                "bbox": c.bbox,
                "text": c.text,
                "section_path": c.section_path,
                "parent_id": c.parent_id,
                "doc_id": (c.payload or {}).get("doc_id"),
            }
            for c in reranked.chunks
        ],
        "trace_events": _trace(
            state, "reranking", f"top={reranked.top_score:.3f} via {reranked.provider}"
        ),
        # stash reranker scores for the CRAG gate
        "web_chunks": state.get("web_chunks", []),
        "_rerank_top": reranked.top_score,  # type: ignore[misc]
        "_rerank_scores": [c.score for c in reranked.chunks],  # type: ignore[misc]
    }


def _route_after_crag(state: QuestGenState) -> str:
    verdict = state.get("crag_verdict", "INCORRECT")
    if verdict == "CORRECT":
        return "synthesize"
    return "web"


async def _crag_grade(state: QuestGenState, ctx: QuestContext) -> QuestGenState:
    top = float(state.get("_rerank_top", 0.0))  # type: ignore[attr-defined]
    scores = list(state.get("_rerank_scores", []))  # type: ignore[attr-defined]
    verdict = grade_retrieval(top, scores)
    return {
        "crag_verdict": verdict,
        "trace_events": _trace(state, "crag_gate", f"{verdict} (top={top:.3f})"),
    }


async def _trusted_web_search(
    state: QuestGenState, ctx: QuestContext
) -> QuestGenState:
    rq = state.get("rewritten_queries", {})
    query_text = rq.get("canonical_en") or state.get("user_query", "")
    results = await tavily_search(query_text)
    web_chunks = to_web_chunks(results)
    if web_chunks:
        rr = ctx.reranker or LexicalReranker()
        scored = await rr.score(query_text, [c.text for c in web_chunks])
        for chunk, s in zip(web_chunks, scored):
            chunk.score = float(min(max(s, 0.0), 1.0))
        web_chunks = [c for c in web_chunks if c.score >= AMBIGUOUS_FLOOR]
        web_chunks.sort(key=lambda c: -c.score)
    return {
        "web_chunks": [
            {
                "url": c.url,
                "domain": c.domain,
                "text": c.text,
                "score": c.score,
                "source_tier": c.source_tier,
            }
            for c in web_chunks
        ],
        "trace_events": _trace(state, "web_search", f"{len(web_chunks)} verified"),
    }


def _route_after_web(state: QuestGenState) -> str:
    if state.get("crag_verdict") == "AMBIGUOUS":
        return "merge"  # AMBIGUOUS always proceeds (local chunks remain usable)
    return "synthesize" if state.get("web_chunks") else "insufficient"


async def _merge_context(state: QuestGenState, ctx: QuestContext) -> QuestGenState:
    merged = list(state.get("retrieved_children", []))
    for i, wc in enumerate(state.get("web_chunks", [])):
        merged.append(
            {
                "point_id": f"web-{i}",
                "score": wc.get("score", 0.0),
                "page_number": 0,
                "bbox": [],
                "text": wc.get("text", ""),
                "section_path": wc.get("domain", ""),
                "source_tier": "VERIFIED_WEB",
                "url": wc.get("url"),
            }
        )
    return {
        "retrieved_children": merged,
        "trace_events": _trace(state, "merge_context", f"+{len(state.get('web_chunks', []))} web"),
    }


async def _return_insufficient(state: QuestGenState, ctx: QuestContext) -> QuestGenState:
    return {
        "status": "INSUFFICIENT_SOURCES",
        "final_quest": None,
        "trace_events": _trace(
            state,
            "insufficient",
            "no verified sources — ask the learner to upload their syllabus",
        ),
    }


def _is_numerical(challenge: dict[str, Any]) -> bool:
    import re

    blob = " ".join(
        [str(challenge.get("prompt", ""))]
        + [str(o.get("label", "")) for o in challenge.get("options", [])]
    )
    return bool(re.search(r"\d", blob)) or "=" in blob


async def _synthesize_quest(state: QuestGenState, ctx: QuestContext) -> QuestGenState:
    rq = state.get("rewritten_queries", {})
    children = state.get("retrieved_children", [])
    profile = _profile(state)

    if not children:
        return {
            "status": "INSUFFICIENT_SOURCES",
            "trace_events": _trace(state, "synthesize", "no context chunks"),
        }
    if not ctx.llm.available:
        return {
            "status": "ERROR",
            "error_detail": "LLM unavailable — refusing to fabricate a quest card",
            "trace_events": _trace(state, "synthesize", "ERROR: no LLM"),
        }

    context_block = "\n\n".join(
        f"[{i + 1}] (page {c.get('page_number', '?')}) {c.get('text', '')[:800]}"
        for i, c in enumerate(children[:5])
    )
    native_pct = profile.get("code_mix_native_pct", 70)
    prompt = (
        "You are VidyaQuest's quest synthesizer. Build ONE VerifiedQuestCard JSON.\n"
        f"Language mix: {native_pct}% native ({profile.get('lang', 'ta')}) : "
        f"{100 - native_pct}% English technical keywords.\n"
        "EVERY content_block MUST include source_chunk_ids referencing the "
        "numbered context chunks below.\n"
        "For numerical challenges include a field `sympy_script` (Python using "
        "only sympy/math/fractions; compute `expected_answer`).\n"
        "Include `prompt_native` (code-mixed/native rendering of the prompt) "
        "and `canonical_en` (the English prompt).\n"
        'Return JSON: {"title", "code_mix_ratio", "content_blocks": '
        '[{"block_id", "text", "text_en", "source_chunk_ids"}], "challenge": '
        '{"type": "MCQ", "prompt", "canonical_en", "prompt_native", "options": '
        '[{"id", "label", "misconception_tag", "feedback"}], "correct_option_id", '
        '"hints": [...], "sympy_script"}, "expected_time_ms", "xp_reward"}\n'
        "Exactly ONE correct option; distractors must be distinct numbers when "
        "numerical.\n\n"
        f"CONTEXT CHUNKS:\n{context_block}\n\n"
        f"LEARNER QUERY: {rq.get('canonical_en', state.get('user_query', ''))}\n"
        f"GOAL: {state.get('goal_text', '')}\n"
        + (f"CRITIQUE — fix these problems: {state.get('critique_feedback', '')}"
           if state.get("critique_feedback")
           else "")
    )
    try:
        draft = await ctx.llm.complete_json(prompt, tier="heavy")
    except Exception as exc:
        return {
            "status": "ERROR",
            "error_detail": f"synthesis failed: {exc}",
            "trace_events": _trace(state, "synthesize", f"ERROR: {exc}"),
        }
    draft.setdefault("quest_id", str(uuid.uuid4()))
    return {
        "draft_quest": draft,
        "status": "OK",
        "trace_events": _trace(state, "synthesizing", draft.get("title", "")),
    }


async def _verify_grounding_node(
    state: QuestGenState, ctx: QuestContext
) -> QuestGenState:
    draft = state.get("draft_quest") or {}
    blocks = draft.get("content_blocks", [])
    retrieved_ids = {c["point_id"] for c in state.get("retrieved_children", [])}
    # web chunks use synthetic ids web-N which are also in the set
    result = await verify_grounding(blocks, retrieved_ids, llm=ctx.llm)
    return {
        "grounding_result": result.as_dict(),
        "trace_events": _trace(
            state, "verifying_grounding", f"score={result.score:.2f}"
        ),
    }


async def _verify_sympy_node(
    state: QuestGenState, ctx: QuestContext
) -> QuestGenState:
    draft = state.get("draft_quest") or {}
    challenge = draft.get("challenge", {})
    if not _is_numerical(challenge):
        return {
            "sympy_result": {"executed": False, "verified": True, "passed": True},
            "trace_events": _trace(state, "verifying_sympy", "skipped (non-numerical)"),
        }
    script = challenge.get("sympy_script") or draft.get("sympy_script")
    if not script:
        return {
            "sympy_result": {
                "executed": False,
                "verified": False,
                "passed": False,
                "error": "numerical challenge missing sympy_script",
            },
            "trace_events": _trace(state, "verifying_sympy", "FAIL: missing script"),
        }
    options = {
        str(o.get("id")): str(o.get("label", ""))
        for o in challenge.get("options", [])
    }
    correct_id = str(challenge.get("correct_option_id", ""))
    result = verify_mcq(script, correct_id, options)
    return {
        "sympy_result": {
            "executed": True,
            "verified": result.passed,
            "passed": result.passed,
            "script": result.script,
            "computed_value": result.computed_value,
            "error": result.error,
        },
        "trace_events": _trace(
            state,
            "verifying_sympy",
            f"{'PASS' if result.passed else 'FAIL: ' + str(result.error)[:120]}",
        ),
    }


async def _verify_parity_node(
    state: QuestGenState, ctx: QuestContext
) -> QuestGenState:
    draft = state.get("draft_quest") or {}
    challenge = draft.get("challenge", {})
    canonical = str(challenge.get("canonical_en") or challenge.get("prompt", ""))
    rendered = str(challenge.get("prompt_native") or challenge.get("prompt", ""))
    result = verify_lingual_parity(canonical, rendered)
    # also check content blocks when both languages present
    for block in draft.get("content_blocks", []):
        en = str(block.get("text_en", ""))
        nat = str(block.get("text", ""))
        if en and nat and en != nat:
            block_result = verify_lingual_parity(en, nat)
            if not block_result.passed:
                result.issues.extend(block_result.issues)
                result.passed = False
    return {
        "parity_result": result.as_dict(),
        "trace_events": _trace(
            state,
            "verifying_parity",
            f"{'PASS' if result.passed else f'FAIL: {len(result.issues)} issue(s)'}",
        ),
    }


def _route_after_gates(state: QuestGenState) -> str:
    grounding_ok = bool(state.get("grounding_result", {}).get("passed", False))
    sympy_ok = bool(state.get("sympy_result", {}).get("passed", False))
    parity_ok = bool(state.get("parity_result", {}).get("passed", False))
    if grounding_ok and sympy_ok and parity_ok:
        return "ok"
    retry = int(state.get("retry_count", 0))
    if retry < MAX_RETRIES:
        problems = []
        if not grounding_ok:
            problems.append(
                f"grounding {state.get('grounding_result', {}).get('score')} "
                f"< floor; missing={state.get('grounding_result', {}).get('missing_chunk_ids')}"
            )
        if not sympy_ok:
            problems.append(f"sympy: {state.get('sympy_result', {}).get('error')}")
        if not parity_ok:
            issues = state.get("parity_result", {}).get("issues", [])
            problems.append(
                "parity: " + "; ".join(i.get("detail", "") for i in issues[:3])
            )
        return "retry"
    return "fallback"


async def _generate_tts_audio(
    state: QuestGenState, ctx: QuestContext
) -> QuestGenState:
    draft = state.get("draft_quest") or {}
    blocks = draft.get("content_blocks", [])
    text = blocks[0].get("text", "") if blocks else draft.get("title", "")
    audio_url = None
    if ctx.voice is not None and text:
        try:
            lang = _profile(state).get("lang", "ta")
            result = await ctx.voice.tts(text[:500], lang=lang)
            audio_url = result.url
        except Exception as exc:
            logger.warning("TTS failed (degrading to browser voice): %s", exc)
    return {
        "trace_events": _trace(state, "tts", audio_url or "browser fallback"),
        "_audio_url": audio_url,  # type: ignore[misc]
    }


async def _persist_quest(state: QuestGenState, ctx: QuestContext) -> QuestGenState:
    from app.repositories import QuestRecord

    draft = state.get("draft_quest") or {}
    grounding = state.get("grounding_result", {})
    sympy = state.get("sympy_result", {})
    quest = QuestRecord(
        id=str(draft.get("quest_id", uuid.uuid4())),
        user_id=state.get("user_id", ""),
        node_id=state.get("node_id", ""),
        payload={**draft, "audio_url": state.get("_audio_url")},
        audio_path=state.get("_audio_url"),
        crag_verdict=state.get("crag_verdict", "CORRECT"),
        grounding_score=float(grounding.get("score", 0.0)),
        sympy_verified=bool(sympy.get("passed", False)),
        sympy_script=sympy.get("script"),
        generation_latency_ms=int((time.perf_counter() - ctx.started_at) * 1000),
    )
    saved = await ctx.repo.save_quest(quest)
    draft["quest_id"] = saved.id
    return {
        "final_quest": draft,
        "status": "OK",
        "generation_latency_ms": saved.generation_latency_ms,
        "trace_events": _trace(state, "ready", saved.id),
    }


async def _fallback_safe_card(
    state: QuestGenState, ctx: QuestContext
) -> QuestGenState:
    """Verification failed after MAX_RETRIES: strictly extractive textbook
    summary + warning flag — never an unverified generated card."""
    children = state.get("retrieved_children", [])
    blocks = []
    for i, c in enumerate(children[:3]):
        blocks.append(
            {
                "block_id": f"fb{i + 1}",
                "text": c.get("text", "")[:500],
                "text_en": c.get("text", "")[:500],
                "source_chunk_ids": [c["point_id"]],
                "citations": [
                    {
                        "source_tier": "TEXTBOOK",
                        "page_number": c.get("page_number"),
                        "bbox": c.get("bbox"),
                        "chunk_id": c["point_id"],
                    }
                ],
            }
        )
    fallback_card = {
        "quest_id": str(uuid.uuid4()),
        "title": "Textbook summary (verification pending)",
        "fallback": True,
        "warning": (
            "Automated verification did not pass after "
            f"{MAX_RETRIES} retries — showing extractive summary only."
        ),
        "content_blocks": blocks,
        "challenge": None,
        "code_mix_ratio": _profile(state).get("code_mix_native_pct", 70),
    }
    from app.repositories import QuestRecord

    quest = QuestRecord(
        id=fallback_card["quest_id"],
        user_id=state.get("user_id", ""),
        node_id=state.get("node_id", ""),
        payload=fallback_card,
        crag_verdict=state.get("crag_verdict", "CORRECT"),
        grounding_score=float(state.get("grounding_result", {}).get("score", 0.0)),
        sympy_verified=False,
        generation_latency_ms=int((time.perf_counter() - ctx.started_at) * 1000),
    )
    saved = await ctx.repo.save_quest(quest)
    fallback_card["quest_id"] = saved.id
    return {
        "final_quest": fallback_card,
        "status": "FALLBACK_SAFE",
        "trace_events": _trace(state, "fallback_safe_card", saved.id),
    }


# ---------------------------------------------------------------------------
# Graph assembly
# ---------------------------------------------------------------------------


def build_quest_graph(ctx: QuestContext):
    """Compile the cyclic StateGraph bound to a QuestContext."""

    async def node(state: QuestGenState) -> QuestGenState:
        raise NotImplementedError

    async def rewrite(state: QuestGenState) -> QuestGenState:
        return await _rewrite_query(state, ctx)

    async def retrieve(state: QuestGenState) -> QuestGenState:
        return await _hybrid_retrieve(state, ctx)

    async def rerank(state: QuestGenState) -> QuestGenState:
        return await _rerank_and_hydrate(state, ctx)

    async def crag(state: QuestGenState) -> QuestGenState:
        return await _crag_grade(state, ctx)

    async def web(state: QuestGenState) -> QuestGenState:
        return await _trusted_web_search(state, ctx)

    async def merge(state: QuestGenState) -> QuestGenState:
        return await _merge_context(state, ctx)

    async def insufficient(state: QuestGenState) -> QuestGenState:
        return await _return_insufficient(state, ctx)

    async def synthesize(state: QuestGenState) -> QuestGenState:
        return await _synthesize_quest(state, ctx)

    async def grounding(state: QuestGenState) -> QuestGenState:
        return await _verify_grounding_node(state, ctx)

    async def sympy(state: QuestGenState) -> QuestGenState:
        return await _verify_sympy_node(state, ctx)

    async def parity(state: QuestGenState) -> QuestGenState:
        return await _verify_parity_node(state, ctx)

    async def tts(state: QuestGenState) -> QuestGenState:
        return await _generate_tts_audio(state, ctx)

    async def persist(state: QuestGenState) -> QuestGenState:
        return await _persist_quest(state, ctx)

    async def fallback(state: QuestGenState) -> QuestGenState:
        return await _fallback_safe_card(state, ctx)

    async def retry_route(state: QuestGenState) -> QuestGenState:
        """Increment retry counter and attach critique before looping back."""
        problems = []
        grounding_ok = bool(state.get("grounding_result", {}).get("passed", False))
        sympy_ok = bool(state.get("sympy_result", {}).get("passed", False))
        parity_ok = bool(state.get("parity_result", {}).get("passed", False))
        if not grounding_ok:
            problems.append(
                f"grounding score {state.get('grounding_result', {}).get('score')} "
                f"is below floor; missing chunk ids: "
                f"{state.get('grounding_result', {}).get('missing_chunk_ids')}"
            )
        if not sympy_ok:
            problems.append(
                f"sympy verification failed: {state.get('sympy_result', {}).get('error')}"
            )
        if not parity_ok:
            issues = state.get("parity_result", {}).get("issues", [])
            problems.append(
                "cross-lingual parity: "
                + "; ".join(str(i.get("detail", "")) for i in issues[:3])
            )
        return {
            "retry_count": int(state.get("retry_count", 0)) + 1,
            "critique_feedback": "; ".join(problems),
            "trace_events": _trace(
                state,
                "retry",
                f"attempt {int(state.get('retry_count', 0)) + 1}/{MAX_RETRIES}",
            ),
        }

    def after_crag(state: QuestGenState) -> str:
        return _route_after_crag(state)

    def after_web(state: QuestGenState) -> str:
        return _route_after_web(state)

    def after_gates(state: QuestGenState) -> str:
        verdict = _route_after_gates(state)
        if verdict == "retry":
            return "retry"
        return verdict

    builder: Any = StateGraph(QuestGenState)
    builder.add_node("rewrite_query", rewrite)
    builder.add_node("hybrid_retrieve", retrieve)
    builder.add_node("rerank_and_hydrate", rerank)
    builder.add_node("crag_grade", crag)
    builder.add_node("trusted_web_search", web)
    builder.add_node("merge_context", merge)
    builder.add_node("return_insufficient", insufficient)
    builder.add_node("synthesize_quest", synthesize)
    builder.add_node("verify_grounding", grounding)
    builder.add_node("verify_sympy", sympy)
    builder.add_node("verify_lingual_parity", parity)
    builder.add_node("retry_gate", retry_route)
    builder.add_node("generate_tts_audio", tts)
    builder.add_node("persist_quest", persist)
    builder.add_node("fallback_safe_card", fallback)

    builder.set_entry_point("rewrite_query")
    builder.add_edge("rewrite_query", "hybrid_retrieve")
    builder.add_edge("hybrid_retrieve", "rerank_and_hydrate")
    builder.add_edge("rerank_and_hydrate", "crag_grade")
    builder.add_conditional_edges(
        "crag_grade",
        after_crag,
        {"synthesize": "synthesize_quest", "web": "trusted_web_search"},
    )
    builder.add_conditional_edges(
        "trusted_web_search",
        after_web,
        {
            "merge": "merge_context",
            "synthesize": "synthesize_quest",
            "insufficient": "return_insufficient",
        },
    )
    builder.add_edge("merge_context", "synthesize_quest")
    builder.add_edge("synthesize_quest", "verify_grounding")
    builder.add_edge("verify_grounding", "verify_sympy")
    builder.add_edge("verify_sympy", "verify_lingual_parity")
    builder.add_conditional_edges(
        "verify_lingual_parity",
        after_gates,
        {"ok": "generate_tts_audio", "retry": "retry_gate", "fallback": "fallback_safe_card"},
    )
    builder.add_edge("retry_gate", "synthesize_quest")  # CYCLE (spec §7)
    builder.add_edge("generate_tts_audio", "persist_quest")
    builder.add_edge("persist_quest", END)
    builder.add_edge("return_insufficient", END)
    builder.add_edge("fallback_safe_card", END)

    return builder.compile()


# ticker label mapping for the SSE stream / RagPipelineTicker
STEP_LABELS = {
    "rewrite_query": "rewriting",
    "hybrid_retrieve": "retrieving",
    "rerank_and_hydrate": "reranking",
    "crag_grade": "crag_gate",
    "trusted_web_search": "trusted_web_search",
    "merge_context": "merge_context",
    "synthesize_quest": "synthesizing",
    "verify_grounding": "verifying_grounding",
    "verify_sympy": "verifying_sympy",
    "verify_lingual_parity": "verifying_parity",
    "retry_gate": "retry",
    "generate_tts_audio": "tts",
    "persist_quest": "persisting",
    "fallback_safe_card": "fallback",
    "return_insufficient": "insufficient",
}
