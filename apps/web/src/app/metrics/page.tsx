/**
 * Judge / Engineering Proof Dashboard placeholder — the real charts
 * (Naive RAG vs Graph-CRAG, SymPy catch-rate, latency/cost) land with the
 * Phase 6 evaluation harness.
 */
export default function MetricsPage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-3xl font-bold">Judge Metrics</h1>
      <p className="max-w-2xl text-slate-600">
        The evaluation dashboard (Naive RAG vs Hybrid Graph-CRAG, SymPy
        catch-rate, cross-lingual recall parity, P95 latency and cost per
        quest) ships with <b>Phase 6 — Evaluation Harness</b>. Raw eval JSON
        will be consumed here.
      </p>
      <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
        <code>evals/run_ragas_eval.py</code> ·{" "}
        <code>evals/run_sympy_stress.py</code> → this page
      </div>
    </div>
  );
}
