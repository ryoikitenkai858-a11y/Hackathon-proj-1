/**
 * Tiny inline glossary for tap-to-translate telemetry (spec §11.2).
 * English ↔ Tamil pairs for the NCERT Ch.12 Electricity demo domain —
 * the same domain the backend seeds (user config: Tamil/Tanglish).
 */
"use client";

export interface GlossaryPair {
  en: string;
  ta: string;
}

export const GLOSSARY: GlossaryPair[] = [
  { en: "resistance", ta: "எதிர்ப்பு" },
  { en: "equivalent resistance", ta: "சமான எதிர்ப்பு" },
  { en: "voltage", ta: "மின்னழுத்தம்" },
  { en: "current", ta: "மின்னோட்டம்" },
  { en: "circuit", ta: "சுற்று" },
  { en: "parallel", ta: "இணையாக" },
  { en: "series", ta: "தொடராக" },
  { en: "ohm", ta: "ஓம்" },
  { en: "reciprocal", ta: "நேர்மாறு" },
  { en: "power", ta: "திறன்" },
  { en: "energy", ta: "ஆற்றல்" },
  { en: "charge", ta: "மின்னூட்டம்" },
  { en: "conductor", ta: "கடத்தி" },
  { en: "cell", ta: "கலம்" },
  { en: "battery", ta: "மின்கலம்" },
];

/** Longest-match scan of a text → glossary hits with offsets. */
export interface GlossaryHit {
  start: number;
  end: number;
  term: GlossaryPair;
}

export function findGlossaryHits(text: string): GlossaryHit[] {
  const lower = text.toLowerCase();
  const hits: GlossaryHit[] = [];
  const taken: Array<[number, number]> = [];
  const candidates = [...GLOSSARY].sort(
    (a, b) => b.en.length - a.en.length,
  );
  for (const term of candidates) {
    let from = 0;
    for (;;) {
      const idx = lower.indexOf(term.en, from);
      if (idx === -1) break;
      const end = idx + term.en.length;
      const before = idx === 0 ? " " : lower[idx - 1] ?? " ";
      const after = lower[end] ?? " ";
      const wordBoundary = /[^a-z]/.test(before) && /[^a-z]/.test(after);
      const overlaps = taken.some(([s, e]) => idx < e && end > s);
      if (wordBoundary && !overlaps) {
        hits.push({ start: idx, end, term });
        taken.push([idx, end]);
      }
      from = end;
    }
  }
  return hits.sort((a, b) => a.start - b.start);
}
