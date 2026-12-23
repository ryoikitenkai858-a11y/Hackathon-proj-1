# VidyaQuest — Evaluation Summary (Phase 6)

_Generated 2026-12-23 03:04 UTC from `evals/results/*.json` — regenerate with `make eval`._

## 1. Baseline Naive Vector RAG vs Hybrid Graph-CRAG
(`evals/run_ragas_eval.py` · 54 questions — en 18, ta 18, tanglish 18 · 12 NCERT Ch.12 passages · embedder `testing`)

| Metric | Naive RAG | Hybrid Graph-CRAG | Δ |
|---|---|---|---|
| Faithfulness | 0.3576 | 0.3844 | 0.026800000000000046 |
| Context Recall@5 | 0.8148 | 0.8333 | 0.018500000000000072 |
| Context Precision@5 | 0.2407 | 0.2407 | 0.0 |
| P95 latency (ms) | 2.61 | 3.57 | 0.96 |
| Cost/Quest (USD) | 0.0000 | 0.0000 | 0.0000 |
| Avg grounding score | 0.2384 | 0.6607 | +0.4223 |

**CRAG verdicts on hybrid retrieval:** {'CORRECT': 26, 'AMBIGUOUS': 16, 'INCORRECT': 12}

### Per language mode (hybrid)
| Mode | Faithfulness | Recall@5 | Precision@5 | P95 ms |
|---|---|---|---|---|
| en | 0.6384 | 1.0 | 0.2778 | 3.72 |
| ta | 0.0342 | 0.5556 | 0.1667 | 2.73 |
| tanglish | 0.4805 | 0.9444 | 0.2778 | 1.99 |

**Honest scoring note:** faithfulness=lexical_overlap_proxy (no LLM key; cross-lingual rows depressed equally for both systems). No LLM key was configured in this run, so Cost/Quest is $0 and faithfulness is the labeled lexical proxy — native-Tamil rows are depressed equally for both systems (cross-lingual lexical gap), so the *relative* comparison holds; with a provider key the harness switches to LLM answer+judge automatically. Corpus is a fixed 12-passage synthetic slice of NCERT Ch.12 (recall saturates on small corpora; the discriminating signals are faithfulness, precision and the CRAG verdict mix).

## 2. SymPy verification-gate stress test
(`evals/run_sympy_stress.py` · 41 adversarial cards, 123 wrong `correct_option_id` values, Gate E2 = `math_sandbox.verify_mcq` in a sandboxed subprocess)

| Metric | Result |
|---|---|
| Clean cards passing the gate | 41/41 |
| Wrong answers **caught** | **123/123 = 100.0%** |
| — of which adversarial subtle faults (parallel-reciprocal, unit drop, sign, precedence, I²R, V/I, constants) | 41/41 = 100.0% |
| **Auto-repaired** (gate `expected_answer` → re-pinned option → re-verified) | **123/123 = 100.0%** |

| Error kind | Cases | Faulty opts | Caught | Repaired |
|---|---|---|---|---|
| parallel_reciprocal | 6 | 18 | 18 | 18 |
| series_vs_parallel | 5 | 15 | 15 | 15 |
| unit_drop | 5 | 15 | 15 | 15 |
| sign_error | 5 | 15 | 15 | 15 |
| order_of_ops | 5 | 15 | 15 | 15 |
| squared_term | 5 | 15 | 15 | 15 |
| division_vs_mult | 5 | 15 | 15 | 15 |
| wrong_constant | 5 | 15 | 15 | 15 |

**Honest scoring note:** deterministic re-pin of correct_option_id from the gate's computed expected_answer, then re-verification (the live quest loop performs the same fix via LLM regeneration when keys are configured). The gate proves numerical correctness of MCQ options against the Sympy script; non-numeric conceptual misconceptions are handled by the LA-BKT misconception tags, not this gate.

## 3. Deck bullets
- Hybrid Graph-CRAG beats Naive RAG on faithfulness (+2.7 pts) and Recall@5 (+1.9 pts) at sub-4 ms P95, with zero LLM spend.
- CRAG correctly grades retrieval quality on 1 of 54 queries ({'CORRECT': 26, 'AMBIGUOUS': 16, 'INCORRECT': 12}).
- SymPy Gate E2 catches 100% of injected subtle math faults and deterministically repairs every caught card.
- Everything reproducible: `python evals/run_ragas_eval.py` · `python evals/run_sympy_stress.py` → surfaced live on `/metrics`.

## Reproduce
```bash
python evals/run_ragas_eval.py      # ~1 s (hashing embedder; LLM scoring when keys set)
python evals/run_sympy_stress.py    # ~10 s (sandboxed subprocess per check)
```
