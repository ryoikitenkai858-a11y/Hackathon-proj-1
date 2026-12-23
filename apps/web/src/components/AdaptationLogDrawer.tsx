/**
 * Collapsible "🧠 AI Adaptation Log" drawer (spec §11.2) — live
 * color-coded diagnoses, LA-BKT delta, FSRS schedule, mutation badges.
 * Listens for the `vq:adaptation` window event after each submit.
 */
"use client";

import { useCallback, useEffect, useState } from "react";
import { Brain, ChevronRight } from "lucide-react";
import {
  getAdaptationLogs,
  type AdaptationLog,
  type DiagnosisTag,
} from "@/lib/api";

const TAG_COLORS: Record<string, string> = {
  PREREQ_GAP: "bg-rose-100 text-rose-800",
  LEXICAL_FRICTION: "bg-amber-100 text-amber-900",
  MODALITY_MISMATCH: "bg-sky-100 text-sky-800",
  SLIP_SPIKE: "bg-orange-100 text-orange-800",
  FAST_GUESS: "bg-violet-100 text-violet-800",
  STREAK_COOLING: "bg-indigo-100 text-indigo-800",
};

function colorFor(tag: string): string {
  return TAG_COLORS[tag] ?? "bg-slate-100 text-slate-700";
}

function DiagnosisChip({ d }: { d: DiagnosisTag }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-bold ${colorFor(d.tag)}`}
      title={d.detail}
    >
      {d.tag}
      <span className="font-medium opacity-70">
        {(d.confidence * 100).toFixed(0)}%
      </span>
    </span>
  );
}

function pct(a: number | null, b: number | null): string {
  if (a == null || b == null) return "—";
  const delta = (b - a) * 100;
  const sign = delta > 0 ? "+" : "";
  return `${sign}${delta.toFixed(1)} pts`;
}

export function AdaptationLogDrawer({ campaignId }: { campaignId: string }) {
  const [open, setOpen] = useState(false);
  const [logs, setLogs] = useState<AdaptationLog[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const res = await getAdaptationLogs(campaignId);
      setLogs(res.logs);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "failed to load");
    }
  }, [campaignId]);

  useEffect(() => {
    void refresh();
    function onUpdate() {
      void refresh();
    }
    window.addEventListener("vq:adaptation", onUpdate);
    return () => window.removeEventListener("vq:adaptation", onUpdate);
  }, [refresh]);

  return (
    <div className="fixed bottom-4 right-4 z-40 flex flex-col items-end gap-2">
      {open && (
        <section
          aria-label="AI adaptation log"
          className="flex h-[70vh] w-[min(26rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
        >
          <header className="flex items-center justify-between border-b border-slate-200 bg-indigo-50 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-bold text-indigo-900">
              <Brain size={16} aria-hidden />
              AI Adaptation Log
            </h2>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Collapse adaptation log"
              className="rounded p-1 text-indigo-700 hover:bg-indigo-100"
            >
              <ChevronRight size={16} aria-hidden className="rotate-180" />
            </button>
          </header>
          <div className="flex-1 space-y-3 overflow-y-auto p-4">
            {error && (
              <p className="text-sm text-rose-600" role="alert">
                {error}
              </p>
            )}
            {!error && logs.length === 0 && (
              <p className="text-sm text-slate-500">
                No adaptations yet — answer a quest and the AI tutor will log
                every diagnosis here.
              </p>
            )}
            {logs.map((log) => (
              <article
                key={log.id}
                className="rounded-xl border border-slate-200 p-3 text-sm"
              >
                <time className="text-xs text-slate-500">
                  {log.created_at
                    ? new Date(log.created_at).toLocaleString()
                    : "just now"}
                </time>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {log.diagnosis_tags.map((d) => (
                    <DiagnosisChip key={d.tag} d={d} />
                  ))}
                </div>
                <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs text-slate-600">
                  <dt className="font-semibold">Mastery (LA-BKT)</dt>
                  <dd>
                    {(log.bkt_before ?? 0).toFixed(2)} →{" "}
                    {(log.bkt_after ?? 0).toFixed(2)}{" "}
                    <span className="text-slate-400">
                      ({pct(log.bkt_before, log.bkt_after)})
                    </span>
                  </dd>
                  <dt className="font-semibold">Slip (dampened)</dt>
                  <dd>
                    {(log.slip_before ?? 0).toFixed(2)} →{" "}
                    {(log.slip_after ?? 0).toFixed(2)}
                  </dd>
                  <dt className="font-semibold">Next review</dt>
                  <dd>
                    {log.fsrs_next_review_hours != null
                      ? `${log.fsrs_next_review_hours.toFixed(1)} h`
                      : "—"}
                  </dd>
                </dl>
                {log.actions_taken.length > 0 && (
                  <ul className="mt-2 flex flex-wrap gap-1.5">
                    {log.actions_taken.map((a, i) => (
                      <li
                        key={`${a.type}-${i}`}
                        className="rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[11px] font-semibold text-amber-900"
                      >
                        {a.type}
                      </li>
                    ))}
                  </ul>
                )}
              </article>
            ))}
          </div>
        </section>
      )}
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-label="Toggle AI adaptation log"
        className="flex items-center gap-2 rounded-full bg-indigo-600 px-4 py-3 text-sm font-bold text-white shadow-lg hover:bg-indigo-500"
      >
        <Brain size={18} aria-hidden />
        🧠 Adaptation Log
      </button>
    </div>
  );
}
