# SymPy verification-gate stress test

- Generated: 2026-12-23T03:03:26.789102+00:00
- Gate: `app.rag.math_sandbox.verify_mcq (Gate E2, sandboxed subprocess)`
- Cases: 41 (clean cards passing: 41/41)
- Faulty options fed: 123
- **Caught: 123/123 = 100.0%** (adversarial subtle faults: 41/41)
- **Auto-repaired: 123/123 = 100.0%**
- Repair: deterministic re-pin of correct_option_id from the gate's computed expected_answer, then re-verification (the live quest loop performs the same fix via LLM regeneration when keys are configured)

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
