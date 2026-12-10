import { Sparkles, ShieldCheck, Languages, WifiOff } from "lucide-react";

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

export default function Home() {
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
        <div className="flex flex-wrap gap-3">
          <a
            href="#main"
            className="rounded-full bg-indigo-600 px-6 py-3 font-semibold text-white shadow-sm hover:bg-indigo-500"
          >
            Start a quest
          </a>
          <a
            href="/metrics"
            className="rounded-full border border-slate-300 bg-white px-6 py-3 font-semibold text-slate-700 hover:border-indigo-400"
          >
            Judge metrics
          </a>
        </div>
      </header>

      <section
        aria-label="Why VidyaQuest"
        className="grid gap-4 sm:grid-cols-2"
      >
        {highlights.map(({ icon: Icon, title, body }) => (
          <article
            key={title}
            className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
          >
            <div className="mb-2 flex items-center gap-2">
              <Icon size={20} className="text-indigo-600" aria-hidden />
              <h2 className="font-semibold text-slate-900">{title}</h2>
            </div>
            <p className="text-sm text-slate-600">{body}</p>
          </article>
        ))}
      </section>

      <footer className="border-t border-slate-200 pt-4 text-sm text-slate-500">
        Phase 1 scaffold — API at{" "}
        <code className="rounded bg-slate-100 px-1">/api</code>, skill tree
        &amp; quest player landing in Phase 4.
      </footer>
    </div>
  );
}
