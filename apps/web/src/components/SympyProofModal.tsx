/**
 * `SymPy Verified ✓` badge + proof modal (spec §11.2) — expands the exact
 * Python/SymPy script that vetted the answer before delivery (§5 Gate E2).
 */
"use client";

import { BadgeCheck } from "lucide-react";
import { Modal } from "./Modal";

export function SympyBadge({
  passed,
  script,
  error,
  onOpen,
}: {
  passed: boolean;
  script?: string | null;
  error?: string | null;
  onOpen: () => void;
}) {
  if (!passed && !error) return null;
  return (
    <button
      type="button"
      onClick={onOpen}
      className={[
        "inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold",
        passed
          ? "bg-emerald-100 text-emerald-800 hover:bg-emerald-200"
          : "bg-rose-100 text-rose-800 hover:bg-rose-200",
      ].join(" ")}
      aria-label={
        passed
          ? "SymPy verified — open the proof script"
          : "SymPy verification failed — open details"
      }
    >
      <BadgeCheck size={14} aria-hidden />
      {passed ? "SymPy Verified ✓" : "SymPy check failed"}
    </button>
  );
}

export function SympyProofModal({
  passed,
  script,
  error,
  onClose,
}: {
  passed: boolean;
  script?: string | null;
  error?: string | null;
  onClose: () => void;
}) {
  return (
    <Modal title="SymPy verification proof" onClose={onClose}>
      <p
        className={[
          "mb-3 rounded-lg px-3 py-2 text-sm font-medium",
          passed
            ? "bg-emerald-50 text-emerald-800"
            : "bg-rose-50 text-rose-800",
        ].join(" ")}
      >
        {passed
          ? "Passed: the expected answer was proven inside a sandboxed Python subprocess before this card reached you."
          : `Failed: ${error ?? "verification did not pass"}`}
      </p>
      {script ? (
        <>
          <h3 className="mb-1 text-sm font-semibold text-slate-700">
            Exact script executed
          </h3>
          <pre
            tabIndex={0}
            aria-label="Python SymPy script"
            className="overflow-x-auto rounded-lg bg-slate-900 p-4 text-xs leading-relaxed text-slate-100"
          >
            {script}
          </pre>
        </>
      ) : (
        <p className="text-sm text-slate-600">
          This card carries no numerical claim, so no symbolic proof was
          required (Gate E2 applies to math answers only).
        </p>
      )}
    </Modal>
  );
}
