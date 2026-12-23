/**
 * Citation pill + PDF viewer modal (spec §11.2.3 / Phase 5) — renders the
 * real seed PDF page with a yellow bbox highlight over the cited passage
 * (pdf.js canvas + absolutely-positioned overlay from the normalized bbox).
 */
"use client";

import { useEffect, useRef, useState } from "react";
import { BookOpenCheck } from "lucide-react";
import * as pdfjs from "pdfjs-dist";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { Modal } from "./Modal";
import type { CitationSource } from "@/lib/api";

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

export function CitationPill({
  source,
  onOpen,
}: {
  source: CitationSource;
  onOpen: () => void;
}) {
  const page = source.page_number;
  const tier = "NCERT";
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

export function CitationPdfModal({
  source,
  onClose,
}: {
  source: CitationSource;
  onClose: () => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(1);
  const [scale, setScale] = useState(1.4);
  const [error, setError] = useState<string | null>(null);
  const [rendering, setRendering] = useState(false);

  const docId = source.doc_id ?? null;
  const wantedPage = Math.max(1, source.page_number ?? 1);

  // Load the PDF once.
  useEffect(() => {
    if (!docId) return;
    let cancelled = false;
    let loaded: PDFDocumentProxy | null = null;
    void (async () => {
      try {
        const task = pdfjs.getDocument(`/api/v1/docs/${docId}/pdf`);
        loaded = await task.promise;
        if (cancelled) {
          await loaded.destroy();
          return;
        }
        setDoc(loaded);
        setPage(Math.min(wantedPage, loaded.numPages));
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "failed to load PDF");
        }
      }
    })();
    return () => {
      cancelled = true;
      void loaded?.destroy();
    };
  }, [docId, wantedPage]);

  // Render the selected page to the canvas.
  useEffect(() => {
    if (!doc || !canvasRef.current) return;
    let cancelled = false;
    let task: { promise: Promise<void>; cancel: () => void } | null = null;
    setRendering(true);
    void (async () => {
      try {
        const p = await doc.getPage(page);
        const viewport = p.getViewport({ scale });
        const canvas = canvasRef.current;
        if (!canvas || cancelled) return;
        const dpr = window.devicePixelRatio || 1;
        canvas.width = Math.floor(viewport.width * dpr);
        canvas.height = Math.floor(viewport.height * dpr);
        canvas.style.width = `${viewport.width}px`;
        canvas.style.height = `${viewport.height}px`;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        task = p.render({
          canvasContext: ctx,
          viewport,
          transform: [dpr, 0, 0, dpr, 0, 0],
        });
        await task.promise;
      } catch (e) {
        if (!cancelled && e instanceof Error && e.name !== "RenderingCancelledException") {
          setError(e.message);
        }
      } finally {
        if (!cancelled) setRendering(false);
      }
    })();
    return () => {
      cancelled = true;
      task?.cancel();
    };
  }, [doc, page, scale]);

  const bbox = source.bbox && source.bbox.length === 4 ? source.bbox : null;
  const [bx0 = 0, by0 = 0, bx1 = 0, by1 = 0] = bbox ?? [];

  return (
    <Modal title="Source citation — PDF" onClose={onClose} side="right">
      <dl className="mb-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
        <dt className="font-semibold text-slate-600">Page</dt>
        <dd>
          {source.page_number ?? "—"}
          {doc ? ` / ${doc.numPages}` : ""}
        </dd>
        <dt className="font-semibold text-slate-600">Section</dt>
        <dd>{source.section_path || "—"}</dd>
        <dt className="font-semibold text-slate-600">Chunk</dt>
        <dd className="font-mono text-xs">{source.chunk_id ?? "—"}</dd>
        <dt className="font-semibold text-slate-600">Rerank score</dt>
        <dd>{source.score != null ? source.score.toFixed(3) : "—"}</dd>
      </dl>

      {error && (
        <p role="alert" className="mb-3 rounded bg-rose-50 p-2 text-sm text-rose-700">
          {error}
        </p>
      )}
      {!docId && !error && (
        <p className="mb-3 rounded bg-slate-50 p-2 text-sm text-slate-600">
          This citation carries no document id — showing metadata only.
        </p>
      )}

      {docId && (
        <div className="relative inline-block max-w-full overflow-auto rounded-lg border border-slate-300">
          <canvas ref={canvasRef} aria-label={`PDF page ${page}`} />
          {bbox && !rendering && (
            <div
              aria-hidden
              className="pointer-events-none absolute bg-yellow-400/40 ring-2 ring-yellow-500"
              style={{
                left: `${bx0 * 100}%`,
                top: `${by0 * 100}%`,
                width: `${(bx1 - bx0) * 100}%`,
                height: `${(by1 - by0) * 100}%`,
              }}
            />
          )}
          {rendering && (
            <div className="absolute inset-0 flex items-center justify-center bg-white/70 text-sm text-slate-500">
              Rendering…
            </div>
          )}
        </div>
      )}

      <div className="mt-3 flex items-center gap-2">
        <button
          type="button"
          onClick={() => setPage((p) => Math.max(1, p - 1))}
          disabled={page <= 1}
          className="rounded-full border border-slate-300 px-3 py-1 text-sm font-semibold disabled:opacity-40"
          aria-label="Previous page"
        >
          ← Prev
        </button>
        <span className="text-sm text-slate-600">Page {page}</span>
        <button
          type="button"
          onClick={() => setPage((p) => Math.min(doc?.numPages ?? p, p + 1))}
          disabled={!doc || page >= (doc.numPages ?? 0)}
          className="rounded-full border border-slate-300 px-3 py-1 text-sm font-semibold disabled:opacity-40"
          aria-label="Next page"
        >
          Next →
        </button>
        <button
          type="button"
          onClick={() => setScale((s) => Math.min(3, s + 0.3))}
          className="ml-auto rounded-full border border-slate-300 px-3 py-1 text-sm font-semibold"
          aria-label="Zoom in"
        >
          Zoom +
        </button>
      </div>

      <blockquote className="mt-4 rounded-lg border-l-4 border-emerald-400 bg-slate-50 p-3 text-sm text-slate-700">
        {source.text || "—"}
      </blockquote>
      <p className="mt-3 text-xs text-slate-500">
        Yellow highlight = the exact bounding box of the cited passage on the
        real page.
      </p>
    </Modal>
  );
}
