/**
 * Bionic Reading formatter (spec §11.3) — bolds the first ~40% of each
 * Latin word for faster scanning. Pure + deterministic so SSR/CSR match.
 */
"use client";

export interface BionicSegment {
  text: string;
  bold: boolean;
}

const WORD_RE = /[A-Za-z][A-Za-z'’-]*/g;

export function splitBionic(text: string): BionicSegment[] {
  const segments: BionicSegment[] = [];
  let last = 0;
  for (const match of text.matchAll(WORD_RE)) {
    const start = match.index ?? 0;
    const word = match[0];
    if (start > last) segments.push({ text: text.slice(last, start), bold: false });
    const cut = Math.max(1, Math.ceil(word.length * 0.4));
    segments.push({ text: word.slice(0, cut), bold: true });
    segments.push({ text: word.slice(cut), bold: false });
    last = start + word.length;
  }
  if (last < text.length) segments.push({ text: text.slice(last), bold: false });
  return segments;
}
