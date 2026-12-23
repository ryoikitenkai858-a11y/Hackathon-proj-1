/**
 * Inline tap-to-translate glossary text (spec §11.2).
 * Every tap visibly increments telemetry, shows the translation inline,
 * and optionally pronounces the word (Web Speech API).
 */
"use client";

import { useMemo, useState } from "react";
import { Languages } from "lucide-react";
import { findGlossaryHits } from "@/lib/glossary";
import { splitBionic } from "@/lib/bionic";
import { useAccessibility } from "@/store/accessibility";

export interface TapTelemetry {
  count: number;
  terms: string[];
}

function BionicText({ text }: { text: string }) {
  const bionic = useAccessibility((s) => s.bionicReading);
  if (!bionic) return <>{text}</>;
  return (
    <>
      {splitBionic(text).map((seg, i) =>
        seg.bold ? (
          <b key={i} className="vq-bionic">
            {seg.text}
          </b>
        ) : (
          <span key={i}>{seg.text}</span>
        ),
      )}
    </>
  );
}

export function GlossaryText({
  text,
  onTap,
  disabled = false,
}: {
  text: string;
  onTap?: (term: string) => void;
  disabled?: boolean;
}) {
  const [revealed, setRevealed] = useState<Set<number>>(new Set());
  const autoRead = useAccessibility((s) => s.autoReadAloud);
  const hits = useMemo(() => findGlossaryHits(text), [text]);

  const parts = useMemo(() => {
    const out: Array<
      { kind: "text"; value: string } | { kind: "term"; value: string; idx: number }
    > = [];
    let cursor = 0;
    hits.forEach((hit, idx) => {
      if (hit.start > cursor) {
        out.push({ kind: "text", value: text.slice(cursor, hit.start) });
      }
      out.push({ kind: "term", value: text.slice(hit.start, hit.end), idx });
      cursor = hit.end;
    });
    if (cursor < text.length) out.push({ kind: "text", value: text.slice(cursor) });
    return out;
  }, [text, hits]);

  function tap(idx: number) {
    const hit = hits[idx];
    if (!hit) return;
    setRevealed((prev) => new Set(prev).add(idx));
    onTap?.(hit.term.en);
    if (autoRead && typeof speechSynthesis !== "undefined") {
      speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(hit.term.ta);
      utter.lang = "ta-IN";
      speechSynthesis.speak(utter);
    }
  }

  return (
    <p className="leading-relaxed">
      {parts.map((part, i) => {
        if (part.kind === "text") {
          return (
            <span key={i}>
              <BionicText text={part.value} />
            </span>
          );
        }
        const hit = hits[part.idx];
        const isOn = revealed.has(part.idx);
        return (
          <span key={i} className="whitespace-nowrap">
            <button
              type="button"
              disabled={disabled}
              onClick={() => tap(part.idx)}
              aria-expanded={isOn}
              aria-label={`Translate ${part.value}${
                isOn ? `, currently ${hit?.term.ta}` : ""
              }`}
              className={[
                "mx-0.5 inline-flex items-center gap-1 rounded px-1 py-0.5 align-baseline text-sm underline decoration-dotted",
                isOn
                  ? "bg-amber-100 text-amber-900 decoration-amber-500"
                  : "text-indigo-700 decoration-indigo-400 hover:bg-indigo-50",
              ].join(" ")}
            >
              <Languages size={12} aria-hidden />
              {part.value}
            </button>
            {isOn && hit && (
              <span className="ml-1 rounded bg-amber-100 px-1.5 py-0.5 text-xs font-semibold text-amber-900">
                {hit.term.ta}
              </span>
            )}
          </span>
        );
      })}
    </p>
  );
}
