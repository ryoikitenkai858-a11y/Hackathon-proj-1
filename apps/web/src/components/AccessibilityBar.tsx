/**
 * Persistent Accessibility Toolbar (spec §11.3) — quick toggles + Alt+A.
 * Phase 1: core toggles wired to the persisted store; Code-Mix slider and
 * preset menu land fully in Phase 4.
 */
"use client";

import { useEffect } from "react";
import { Eye, Volume2, Contrast, Type, Focus } from "lucide-react";
import { useAccessibility } from "@/store/accessibility";

function Toggle({
  label,
  active,
  onToggle,
  children,
}: {
  label: string;
  active: boolean;
  onToggle: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      aria-label={label}
      title={label}
      onClick={onToggle}
      className={[
        "inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm font-medium",
        "transition-colors focus-visible:outline-3",
        active
          ? "border-indigo-600 bg-indigo-600 text-white"
          : "border-slate-300 bg-white text-slate-700 hover:border-indigo-400",
      ].join(" ")}
    >
      {children}
      <span className="hidden sm:inline">{label}</span>
    </button>
  );
}

export function AccessibilityBar() {
  const prefs = useAccessibility();

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.altKey && e.key.toLowerCase() === "a") {
        e.preventDefault();
        document
          .querySelector<HTMLButtonElement>("#a11y-toolbar")
          ?.focus();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div
      id="a11y-toolbar"
      role="toolbar"
      aria-label="Accessibility preferences"
      aria-orientation="horizontal"
      tabIndex={-1}
      className="sticky top-0 z-40 flex flex-wrap items-center gap-2 border-b border-slate-200 bg-white/95 px-4 py-2 backdrop-blur"
    >
      <Toggle
        label="Dyslexia Font"
        active={prefs.dyslexiaFont}
        onToggle={() => prefs.set({ dyslexiaFont: !prefs.dyslexiaFont })}
      >
        <Type size={16} aria-hidden />
      </Toggle>
      <Toggle
        label="High Contrast"
        active={prefs.highContrast}
        onToggle={() => prefs.set({ highContrast: !prefs.highContrast })}
      >
        <Contrast size={16} aria-hidden />
      </Toggle>
      <Toggle
        label="Calm Mode"
        active={prefs.calmMode}
        onToggle={() => prefs.set({ calmMode: !prefs.calmMode })}
      >
        <Focus size={16} aria-hidden />
      </Toggle>
      <Toggle
        label="Bionic Reading"
        active={prefs.bionicReading}
        onToggle={() => prefs.set({ bionicReading: !prefs.bionicReading })}
      >
        <Eye size={16} aria-hidden />
      </Toggle>
      <Toggle
        label="Auto Read Aloud"
        active={prefs.autoReadAloud}
        onToggle={() => prefs.set({ autoReadAloud: !prefs.autoReadAloud })}
      >
        <Volume2 size={16} aria-hidden />
      </Toggle>

      <label className="ml-auto flex items-center gap-2 text-sm text-slate-600">
        <span>Tamil</span>
        <input
          type="range"
          min={0}
          max={90}
          step={5}
          value={prefs.codeMixNativePct}
          aria-label="Native language code-mix percentage"
          onChange={(e) =>
            prefs.set({ codeMixNativePct: Number(e.target.value) })
          }
          className="w-28 accent-indigo-600"
        />
        <span>{prefs.codeMixNativePct}%</span>
      </label>
    </div>
  );
}
