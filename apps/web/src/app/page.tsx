/**
 * Hero & Quick Onboarding (spec §11.2.1) — goal text / 1-click real NCERT
 * demo, native language + starting code-mix slider, accessibility profile
 * preset. Creates the campaign and jumps into the skill tree.
 */
"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  Sparkles,
  ShieldCheck,
  Languages,
  WifiOff,
  Rocket,
  BookOpen,
} from "lucide-react";
import { createCampaign } from "@/lib/api";
import {
  useAccessibility,
  type PresetName,
} from "@/store/accessibility";

const highlights = [
  {
    icon: ShieldCheck,
    title: "Verified Graph-CRAG",
    body: "Every claim cites a real textbook page; every math answer is proven in a SymPy sandbox before it reaches you.",
  },
  {
    icon: Languages,
    title: "Vernacular Bridge",
    body: "Adaptive Tamil ↔ English code-mixing that graduates you toward English exam fluency as mastery climbs.",
  },
  {
    icon: Sparkles,
    title: "Side-Quests, not failures",
    body: "Struggling concepts glow into remedial side-quests inside your skill tree — never a red 'You Failed'.",
  },
  {
    icon: WifiOff,
    title: "Works offline",
    body: "Download a campaign and keep learning on the bus or with flaky venue Wi-Fi. Telemetry syncs when you're back.",
  },
];

const CODE_MIX_PRESETS = [
  { label: "80:20 (Tamil-heavy)", value: 80 },
  { label: "50:50 (balanced)", value: 50 },
  { label: "20:80 (English-heavy)", value: 20 },
];

const PRESETS: PresetName[] = [
  "Default",
  "Vernacular Bridge",
  "ADHD Focus",
  "Dyslexia Friendly",
  "Voice-First",
];

const NCERT_DEMO_GOAL =
  "Master NCERT Class 10 Science Chapter 12 — Electricity: series and " +
  "parallel circuits, Ohm's law, resistivity and power.";

export default function Home() {
  const router = useRouter();
  const prefs = useAccessibility();
  const [goal, setGoal] = useState("");
  const [nativeLang, setNativeLang] = useState("ta");
  const [preset, setPreset] = useState<PresetName>("Default");
  const [busy, setBusy] = useState<"demo" | "custom" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function start(goalText: string, kind: "demo" | "custom") {
    if (busy || goalText.trim().length < 3) return;
    setBusy(kind);
    setError(null);
    try {
      const res = await createCampaign({
        goal_text: goalText.trim(),
        native_lang: nativeLang,
        starting_code_mix_pct: prefs.codeMixNativePct,
        title: kind === "demo" ? "NCERT Ch.12 Electricity — Demo" : undefined,
      });
      router.push(`/campaign/${res.campaign.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not create campaign");
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-col gap-10">
      <header className="flex flex-col gap-4">
        <p className="text-sm font-semibold uppercase tracking-wide text-indigo-600">
          GHCI 2027 · Problem Statement 2 — Accessible Learning
        </p>
        <h1 className="text-4xl font-bold leading-tight text-slate-900 sm:text-5xl">
          VidyaQuest
        </h1>
        <p className="max-w-2xl text-lg text-slate-600">
          An offline-capable, multimodal, self-correcting RPG learning system
          powered by Verified Graph-CRAG — built for first-gen vernacular-medium
          learners moving into dense English STEM education.
        </p>
      </header>

      {/* Onboarding */}
      <section
        aria-label="Start a campaign"
        className="rounded-3xl border border-indigo-100 bg-white p-6 shadow-sm"
      >
        <h2 className="mb-1 text-lg font-bold">Start your quest</h2>
        <p className="mb-4 text-sm text-slate-600">
          Pick a goal, your language, and how much Tamil ↔ English code-mixing
          you want to start with.
        </p>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5 text-sm font-semibold text-slate-700">
            Native language
            <select
              value={nativeLang}
              onChange={(e) => setNativeLang(e.target.value)}
              className="rounded-xl border border-slate-300 px-3 py-2.5 font-normal text-slate-900"
            >
              <option value="ta">தமிழ் (Tamil)</option>
              <option value="hi">हिन्दी (Hindi)</option>
              <option value="te">తెలుగు (Telugu)</option>
              <option value="kn">ಕನ್ನಡ (Kannada)</option>
              <option value="ml">മലയാളം (Malayalam)</option>
              <option value="en">English</option>
            </select>
          </label>

          <label className="flex flex-col gap-1.5 text-sm font-semibold text-slate-700">
            Accessibility preset
            <select
              value={preset}
              onChange={(e) => {
                const p = e.target.value as PresetName;
                setPreset(p);
                prefs.applyPreset(p);
              }}
              className="rounded-xl border border-slate-300 px-3 py-2.5 font-normal text-slate-900"
            >
              {PRESETS.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>
        </div>

        <fieldset className="mt-4">
          <legend className="mb-2 text-sm font-semibold text-slate-700">
            Starting code-mix (native %)
          </legend>
          <div className="flex flex-wrap gap-2">
            {CODE_MIX_PRESETS.map((p) => (
              <button
                key={p.value}
                type="button"
                aria-pressed={prefs.codeMixNativePct === p.value}
                onClick={() => prefs.set({ codeMixNativePct: p.value })}
                className={[
                  "rounded-full border px-4 py-2 text-sm font-semibold",
                  prefs.codeMixNativePct === p.value
                    ? "border-indigo-600 bg-indigo-600 text-white"
                    : "border-slate-300 bg-white text-slate-700 hover:border-indigo-400",
                ].join(" ")}
              >
                {p.label}
              </button>
            ))}
          </div>
          <input
            type="range"
            min={0}
            max={90}
            step={5}
            value={prefs.codeMixNativePct}
            aria-label="Custom native code-mix percentage"
            onChange={(e) =>
              prefs.set({ codeMixNativePct: Number(e.target.value) })
            }
            className="mt-3 w-full max-w-sm accent-indigo-600"
          />
        </fieldset>

        <label className="mt-4 flex flex-col gap-1.5 text-sm font-semibold text-slate-700">
          Your learning goal
          <textarea
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            rows={3}
            placeholder="e.g. Understand series vs parallel circuits before Friday's test…"
            className="rounded-xl border border-slate-300 px-3 py-2.5 font-normal text-slate-900"
          />
        </label>

        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            onClick={() => void start(NCERT_DEMO_GOAL, "demo")}
            disabled={busy !== null}
            className="inline-flex items-center gap-2 rounded-full bg-indigo-600 px-6 py-3 font-semibold text-white shadow-sm hover:bg-indigo-500 disabled:opacity-60"
          >
            <BookOpen size={17} aria-hidden />
            {busy === "demo" ? "Building skill tree…" : "1-click NCERT demo"}
          </button>
          <button
            type="button"
            onClick={() => void start(goal, "custom")}
            disabled={busy !== null || goal.trim().length < 3}
            className="inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white px-6 py-3 font-semibold text-slate-700 hover:border-indigo-400 disabled:opacity-50"
          >
            <Rocket size={17} aria-hidden />
            {busy === "custom" ? "Building skill tree…" : "Start my campaign"}
          </button>
        </div>
        <p className="mt-3 text-xs text-slate-500">
          PDF upload is ingested server-side via{" "}
          <code className="rounded bg-slate-100 px-1">make seed</code> (Phase 2
          pipeline) — the demo campaign uses the seeded NCERT chapter.
        </p>
        {error && (
          <p role="alert" className="mt-3 text-sm font-semibold text-rose-600">
            {error}
          </p>
        )}
      </section>

      <section aria-label="Why VidyaQuest" className="grid gap-4 sm:grid-cols-2">
        {highlights.map((h) => (
          <article
            key={h.title}
            className="rounded-2xl border border-slate-200 bg-white p-5"
          >
            <h3 className="mb-1.5 flex items-center gap-2 font-bold text-slate-900">
              <h.icon size={18} aria-hidden className="text-indigo-600" />
              {h.title}
            </h3>
            <p className="text-sm text-slate-600">{h.body}</p>
          </article>
        ))}
      </section>
    </div>
  );
}
