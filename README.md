# VidyaQuest

> **Learn. Level up. In your language.**
> An offline-capable, multimodal, self-correcting RPG learning system powered by Verified Graph-CRAG.

**GHCI 2027 — Problem Statement 2: Accessible Learning** · Theme: *Human-Centered AI: Solving for Scale, Solving for All*

**One-line pitch:** A Verified Graph-CRAG + Agentic LangGraph RPG that adapts language ratio, cognitive load, and teaching modality in real time based on how a learner actually struggles — for first-gen vernacular-medium learners transitioning into dense English STEM education.

## Problem → Solution

| Barrier | VidyaQuest layer |
|---|---|
| Dense English-only textbooks | **Vernacular Bridge** — adaptive Tamil ↔ English code-mixing (80:20 → 20:80) with tap-to-translate glossary loot |
| Cognitive overload / ADHD / dyslexia | **Adaptive Cognitive Load** — Calm Mode, OpenDyslexic, chunk-shrinking to ≤35 words, Bionic Reading |
| Zero personalized feedback | **LA-BKT + FSRS engine** — separates *language friction* from *concept deficit*, renders memory decay as RPG **Shield HP** |
| Hallucinated AI answers (PS3-grade) | **Verification Shield** — every claim cites a real PDF page/bbox; every math answer proven in a SymPy sandbox |
| Unverified self-study | **Graph-CRAG retrieval** over real NCERT/NPTEL material with trusted academic-web fallback |

## Repository layout

```
.
├── docker-compose.yml      # postgres · qdrant · redis · api · worker
├── Makefile                # up / test / api / web / seed / eval
├── .env.example            # all env vars (never commit real keys)
├── PROGRESS.md             # phase-by-phase progress tracker
├── data/seed_pdfs/         # real NCERT / NPTEL PDFs go here
├── evals/                  # RAGAS + SymPy evaluation harness (Phase 6)
└── apps/
    ├── api/                # FastAPI + LangGraph + Pydantic v2 (Python 3.11+)
    │   ├── alembic/        # migrations (0001_initial = 14 tables)
    │   └── app/
    │       ├── adaptive/   # bkt.py · fsrs_engine.py · policy.py · boss_fight.py
    │       ├── rag/        # math_sandbox.py · retriever.py (+ Phase 2 pipeline)
    │       └── tests/      # 100 unit tests
    └── web/                # Next.js 15 · React 19 · Tailwind v4 · PWA
```

## Quickstart

```bash
# 1. Environment
cp .env.example .env

# 2. Infrastructure + services (Postgres, Qdrant, Redis, API, worker)
make up

# 3. Migrations
make migrate

# 4. Backend unit tests (no infra needed)
python3 -m venv .venv && .venv/bin/pip install -e "apps/api[dev]"
cd apps/api && ../.venv/bin/python -m pytest -q    # -> 215 passed

# 5. Seed a textbook PDF (dry-run first, then full ingest with infra up)
cd apps/api && ../.venv/bin/python -m app.scripts.seed_textbooks \
  --pdf ../../data/seed_pdfs/<your>.pdf --title "NCERT Class 10 Science" \
  --chapter "Ch. 12 Electricity" --dry-run

# 6. Frontend
cd apps/web && npm install && npm run dev
```

Local API: <http://localhost:8000> (docs at `/docs`, health at `/health`).
Local web: <http://localhost:3000> (proxies `/api/*` to the backend).

## Phase status

See **[PROGRESS.md](./PROGRESS.md)** for the full spec-aligned tracker.

- ✅ **Phase 1** — Scaffold, infra & unit-tested math engines (LA-BKT, FSRS Shield HP, SymPy sandbox, 5-rule policy, RRF) · `/health` checks Postgres+Qdrant+Redis
- ✅ **Phase 2** — Multimodal Graph-CRAG ingestion & retrieval: line-level PDF parse → parent/child chunks + contextual headers → bge-m3 dual indexing → NetworkX DAG → parallel Dense/Sparse/Graph + RRF + rerank → CRAG gate with Tavily allowlist → grounding + cross-lingual parity gates · `pytest` **178/178**
- ✅ **Phase 3** — LangGraph cyclic quest synthesis (rewrite → retrieve → rerank → CRAG → synth → grounding/SymPy/parity → retry⇄ synth ≤2 → TTS → persist) with SSE trace streaming; campaign/boss/voice routers; live `SIDE_QUEST` spawn + code-mix/modality adaptation; Feynman 4-item boss grader; Sarvam → edge-tts → Web Speech voice chain · `pytest` **215/215**
- ✅ **Phase 4** — Frontend RPG core: onboarding → React Flow skill tree (animated live Side-Quest insertion) → QuestPlayer (SSE pipeline ticker, tap-to-translate glossary telemetry, native voice + speed, citation pills, SymPy proof modal, 3-level hints) → Feynman Boss arena (push-to-talk + text) → 🧠 Adaptation Log drawer · persistent AccessibilityBar (OpenDyslexic, AAA contrast, Calm, Bionic, font scale, auto-read, code-mix) · `npm run build` green
- ⬜ Phase 5 — Stage-stealing multipliers (PDF bbox viewer, sonifier, offline PWA, +5 Days sim, replay mode)
- ⬜ Phase 4 — Frontend core RPG, quest player & accessibility
- ⬜ Phase 5 — Stage-stealing multipliers (PDF citations, sonifier, offline PWA, metrics)
- ⬜ Phase 6 — Evaluation harness & proof artifacts

## Engineering principles (non-negotiable)

1. **No fake AI on live paths** — real models, real Qdrant retrieval, real math; only a clearly labeled `Ctrl+Shift+D` replay mode for venue Wi-Fi emergencies.
2. **Strict contracts** — Pydantic v2 backend, strict TypeScript frontend, no `any`.
3. **Accessibility first** — semantic HTML, ARIA, full keyboard nav, WCAG AAA contrast, reduced-motion, read-aloud everywhere.
4. **Every claim cited; every number proven** — `doc_id` + `page_number` + `bbox` or whitelisted URL; SymPy gate before any quest card ships.
5. **Graceful fallbacks** — unset optional keys (Sarvam, Tavily, Langfuse) log a warning and degrade cleanly.

## Never commit

Real credentials, student data, or licensed PDFs you do not have rights to redistribute.
