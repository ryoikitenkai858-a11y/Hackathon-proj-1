# RAG evaluation — Naive Vector RAG vs Hybrid Graph-CRAG

- Generated: 2026-12-23T03:06:50.901953+00:00
- Scoring: faithfulness=lexical_overlap_proxy (no LLM key; cross-lingual rows depressed equally for both systems)
- Corpus: 12 passages (eval-ncert-ch12) · testset: 54 questions (en=18, ta=18, tanglish=18)

## Overall

| Metric | Naive RAG | Hybrid Graph-CRAG | Δ |
|---|---|---|---|
| Faithfulness | 0.3576 | 0.3844 | ✅ hybrid |
| Context Recall@5 | 0.8148 | 0.8333 | ✅ hybrid |
| Context Precision@5 | 0.2407 | 0.2407 | ✅ hybrid |
| P95 latency (ms) | 2.77 | 3.75 | ⚠️ naive |
| Cost/Quest (USD) | 0.0 | 0.0 | ✅ hybrid |
| Avg grounding score | 0.2384 | 0.6607 | ✅ hybrid |

## Per language mode (Hybrid)

| Mode | Faithfulness | Recall@5 | Precision@5 | P95 ms |
|---|---|---|---|---|
| en | 0.6384 | 1.0 | 0.2778 | 3.98 |
| ta | 0.0342 | 0.5556 | 0.1667 | 3.55 |
| tanglish | 0.4805 | 0.9444 | 0.2778 | 3.6 |

CRAG verdicts: {'CORRECT': 26, 'AMBIGUOUS': 16, 'INCORRECT': 12}
