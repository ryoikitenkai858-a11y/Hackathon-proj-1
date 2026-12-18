/**
 * Live RAG pipeline ticker (spec §11.2) — animates each graph stage as
 * SSE `trace` events arrive: Hybrid Search → Rerank → CRAG → SymPy ✓ …
 */
"use client";

export interface TickerStep {
  key: string;
  label: string;
}

export const PIPELINE_STEPS: TickerStep[] = [
  { key: "rewriting", label: "Query rewrite" },
  { key: "retrieving", label: "Hybrid search" },
  { key: "reranking", label: "Rerank" },
  { key: "crag_gate", label: "CRAG gate" },
  { key: "trusted_web_search", label: "Trusted web" },
  { key: "merge_context", label: "Merge context" },
  { key: "synthesizing", label: "Synthesize" },
  { key: "verifying_grounding", label: "Grounding" },
  { key: "verifying_sympy", label: "SymPy" },
  { key: "verifying_parity", label: "Parity" },
  { key: "tts", label: "Voice" },
  { key: "persisting", label: "Save" },
];

function statusOf(step: string, seen: Set<string>, active: string | null) {
  if (step === active) return "active" as const;
  if (seen.has(step)) return "done" as const;
  return "pending" as const;
}

export function RagPipelineTicker({
  traceSteps,
  activeStep,
}: {
  traceSteps: string[];
  activeStep: string | null;
}) {
  const seen = new Set(traceSteps);
  // Collapse web-skip branches: only show the branch actually taken.
  const steps = PIPELINE_STEPS.filter((s) => {
    if (s.key === "trusted_web_search" || s.key === "merge_context") {
      return seen.has(s.key) || activeStep === s.key;
    }
    return true;
  });

  return (
    <ol
      aria-label="Retrieval pipeline progress"
      className="flex flex-wrap items-center gap-x-1 gap-y-2 text-xs"
    >
      {steps.map((step, i) => {
        const state = statusOf(step.key, seen, activeStep);
        return (
          <li key={step.key} className="flex items-center gap-1">
            <span
              aria-current={state === "active" ? "step" : undefined}
              className={[
                "inline-flex items-center gap-1 rounded-full px-2 py-1 font-medium",
                state === "done"
                  ? "bg-emerald-100 text-emerald-800"
                  : state === "active"
                    ? "bg-indigo-600 text-white"
                    : "bg-slate-100 text-slate-400",
              ].join(" ")}
            >
              {state === "done" ? "✓" : state === "active" ? "…" : "·"}
              {step.label}
            </span>
            {i < steps.length - 1 && (
              <span aria-hidden className="text-slate-300">
                →
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}
