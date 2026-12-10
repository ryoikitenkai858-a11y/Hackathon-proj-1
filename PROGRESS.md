# VidyaQuest — Progress Tracker

> Overall status: **Phase 1 complete (scaffold + unit-tested math engines)** — Phase 2 next.
> Aligned to the master agent specification (GHCI 2027 · PS2 Accessible Learning), Section 14.

## Phase 1 — Scaffold, Infra & Unit-Tested Math Engines ✅

**Status:** ✅ Complete (2026-12-10) — `pytest` 100/100 green

| # | Milestone | Status |
|---|-----------|--------|
| 1 | Monorepo init (`apps/api`, `apps/web`, `evals`, `data/`) | ✅ Done |
| 2 | `docker-compose.yml` — Postgres 16, Qdrant, Redis, API, worker | ✅ Done |
| 3 | FastAPI app + pydantic-settings config + CORS + lifespan | ✅ Done |
| 4 | SQLAlchemy async models (14 tables, spec §8.1) | ✅ Done |
| 5 | Alembic migration `0001_initial` (offline SQL verified) | ✅ Done |
| 6 | Next.js 15 + Tailwind v4 + shadcn-style UI scaffold | ✅ Done |
| 7 | `app/adaptive/bkt.py` — LA-BKT w/ lexical-friction slip dampening | ✅ Done |
| 8 | `app/adaptive/fsrs_engine.py` — FSRS v5 → RPG Shield HP | ✅ Done |
| 9 | `app/rag/math_sandbox.py` — AST whitelist + subprocess SymPy gate | ✅ Done |
| 10 | `app/adaptive/policy.py` — 5 diagnostic rules → RPG mutations | ✅ Done |
| 11 | `app/rag/retriever.py` — RRF fusion (dense/sparse/graph) | ✅ Done |
| 12 | `/health` checks Postgres + Qdrant + Redis (graceful degrade) | ✅ Done |
| 13 | Unit tests: bkt, fsrs, math_sandbox, policy, rrf, health | ✅ Done |

**Acceptance:** ✅ `pytest app/tests` → **100 passed**; ✅ `/health` reports all three components.

---

## Phase 2 — Multimodal Graph-CRAG Ingestion & Retrieval (TIER 1)

**Status:** ⬜ Not started

| # | Milestone | Status |
|---|-----------|--------|
| 1 | `ingestion.py` — Docling + PyMuPDF fallback, layout-aware parsing | ⬜ Not started |
| 2 | Parent-child hierarchical chunking + contextual headers | ⬜ Not started |
| 3 | `embeddings.py` — bge-m3 dense (1024-d) + sparse → Qdrant | ⬜ Not started |
| 4 | `graph_builder.py` — NetworkX prerequisite DAG (cycle-safe) | ⬜ Not started |
| 5 | `diagram_extractor.py` — VLM spatial graph extraction | ⬜ Not started |
| 6 | `query_processor.py` — ASR cleanup + dual query + HyDE | ⬜ Not started |
| 7 | Parallel retriever (Dense+Sparse+Graph) + reranker (bge-reranker-v2-m3) | ⬜ Not started |
| 8 | `crag.py` — relevance gate + Tavily academic allowlist | ⬜ Not started |
| 9 | `verifier.py` — entailment + SymPy + cross-lingual parity | ⬜ Not started |
| 10 | `seed_textbooks.py` — NCERT Ch. 12 Electricity end-to-end ingest | ⬜ Not started |

**Acceptance:** Tamil/Tanglish query retrieves exact English NCERT page with `page_number` + `bbox` + top-5 rerank score; out-of-corpus query triggers Tavily whitelisted fallback.

---

## Phase 3 — LangGraph Quest Synthesis, Boss Fight & Voice (TIER 1)

**Status:** ⬜ Not started

| # | Milestone | Status |
|---|-----------|--------|
| 1 | `quest_graph.py` cyclic StateGraph + SSE trace streaming | ⬜ Not started |
| 2 | `POST /campaigns`, quest stream, submit → live side-quest spawn | ⬜ Not started |
| 3 | `boss_fight.py` — 4-item Feynman checklist rubric grader | ⬜ Not started |
| 4 | `indic_voice.py` — Sarvam STT/TTS + Web Speech fallback | ⬜ Not started |

**Acceptance:** 2 wrong answers + 3 translate taps spawn a real `SIDE_QUEST` node, shift code-mix %, switch modality to `VOICE_ANALOGY`, log to `adaptation_logs`.

---

## Phase 4 — Frontend Core RPG, Quest Player & Accessibility (TIER 1)

**Status:** ⬜ Not started

| # | Milestone | Status |
|---|-----------|--------|
| 1 | Onboarding page (goal / PDF / NCERT demo + code-mix slider) | ⬜ Not started |
| 2 | React Flow `SkillTreeCanvas` + animated live side-quest insert | ⬜ Not started |
| 3 | `QuestPlayer` — RAG ticker, glossary pills, citations, SymPy modal | ⬜ Not started |
| 4 | `FeynmanBossArena` + `AdaptationLogDrawer` | ⬜ Not started |
| 5 | Full `AccessibilityBar` (font scale, presets, Alt+A) | ⬜ Not started |

**Acceptance:** end-to-end playable demo in English + native language, keyboard navigable, zero console errors, `npm run build` green.

---

## Phase 5 — Stage-Stealing Multipliers (TIER 2)

**Status:** ⬜ Not started

| # | Milestone | Status |
|---|-----------|--------|
| 1 | `CitationPdfModal` — real PDF page + yellow bbox highlight | ⬜ Not started |
| 2 | `DiagramSonifier` — interactive SVG + Web Audio pitch sweep | ⬜ Not started |
| 3 | Offline PWA — Serwist + Dexie + pendingTelemetry auto-sync | ⬜ Not started |
| 4 | `+5 Days Sim` FSRS decay demo button | ⬜ Not started |
| 5 | `/metrics` judge dashboard + `Ctrl+Shift+D` replay mode | ⬜ Not started |
| 6 | Langfuse instrumentation | ⬜ Not started |

**Acceptance:** DevTools offline still plays cached quests, audio, MCQ grading, sonification; syncs on reconnect.

---

## Phase 6 — Evaluation Harness & Proof Artifacts

**Status:** ⬜ Not started

| # | Milestone | Status |
|---|-----------|--------|
| 1 | `evals/run_ragas_eval.py` — Naive RAG vs Hybrid Graph-CRAG (50–100 Qs) | ⬜ Not started |
| 2 | `evals/run_sympy_stress.py` — math error catch-rate | ⬜ Not started |
| 3 | Pre-test vs post-test student study harness | ⬜ Not started |
| 4 | JSON → `/metrics` page + Markdown summary table | ⬜ Not started |

---

## Changelog

| Date | Change |
|------|--------|
| 2026-12-10 | Progress tracker created (generic milestones). |
| 2026-12-10 | **Phase 1 complete** — scaffold + 4 math engines + RRF + health; pytest 100/100 green; tracker realigned to spec §14 (6 phases). |
