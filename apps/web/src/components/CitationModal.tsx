/**
 * Citation pill + detail slide-over (spec §11.2). Phase 4 shows the real
 * page/bbox provenance; Phase 5 upgrades this to the PDF bbox highlighter.
 */
"use client";

import { BookOpenCheck } from "lucide-react";
import { Modal } from "./Modal";
import type { CitationSource } from "@/lib/api";

export function CitationPill({
  source,
  onOpen,
}: {
  source: CitationSource;
  onOpen: () => void;
}) {
  const page = source.page_number;
  const tier = (source.section_path ?? "TEXTBOOK").split(" ")[0];
  return (
    <button
      type="button"
      onClick={onOpen}
      className="inline-flex items-center gap-1 rounded-full border border-emerald-300 bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
      aria-label={`Open citation: ${tier} page ${page ?? "?"}`}
    >
      <BookOpenCheck size={12} aria-hidden />
      {tier} p.{page ?? "?"} ✓
    </button>
  );
}

export function CitationModal({
  source,
  onClose,
}: {
  source: CitationSource;
  onClose: () => void;
}) {
  return (
    <Modal title="Source citation" onClose={onClose} side="right">
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
        <dt className="font-semibold text-slate-600">Tier</dt>
        <dd>{source.section_path ? "TEXTBOOK" : "TEXTBOOK"}</dd>
        <dt className="font-semibold text-slate-600">Page</dt>
        <dd>{source.page_number ?? "—"}</dd>
        <dt className="font-semibold text-slate-600">Section</dt>
        <dd>{source.section_path || "—"}</dd>
        <dt className="font-semibold text-slate-600">Chunk</dt>
        <dd className="font-mono text-xs">{source.chunk_id ?? "—"}</dd>
        <dt className="font-semibold text-slate-600">Rerank score</dt>
        <dd>{source.score != null ? source.score.toFixed(3) : "—"}</dd>
        <dt className="font-semibold text-slate-600">Bounding box</dt>
        <dd className="font-mono text-xs">
          {source.bbox && source.bbox.length === 4
            ? `[${source.bbox.map((v) => v.toFixed(3)).join(", ")}]`
            : "—"}
        </dd>
      </dl>
      <h3 className="mb-1 mt-4 text-sm font-semibold text-slate-700">
        Retrieved passage
      </h3>
      <blockquote className="rounded-lg border-l-4 border-emerald-400 bg-slate-50 p-3 text-sm text-slate-700">
        {source.text || "—"}
      </blockquote>
      <p className="mt-4 text-xs text-slate-500">
        Every claim in this card cites a real ingested page — the yellow bbox
        overlay lands in Phase 5 with the PDF viewer.
      </p>
    </Modal>
  );
}
