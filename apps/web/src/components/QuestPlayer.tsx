/**
 * Micro-Quest Player (spec §11.2 / Phase 5) — streams a generated card
 * over SSE with a live RagPipelineTicker, inline GlossaryText tap
 * telemetry, native voice + speed, citation pills → PDF bbox viewer,
 * Sympy proof modal, progressive hints, MCQ → submit → adaptation toast.
 *
 * Phase 5 additions:
 *  - Offline: serves the Dexie-cached quest, queues telemetry, grades MCQ
 *    locally, and syncs via /telemetry/sync-batch on reconnect (§11.5).
 *  - Replay: Ctrl+Shift+D replays the last authentic run (§11.6).
 *  - Diagram Explorer tab with offline Web Audio sonification (§11.4).
 */
"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  Lightbulb,
  Play,
  RefreshCw,
  Sparkles,
  Volume2,
  WifiOff,
  XCircle,
} from "lucide-react";
import {
  streamQuest,
  submitQuest,
  tts,
  type Challenge,
  type ContentBlock,
  type QuestPayload,
  type SubmitResponse,
} from "@/lib/api";
import { RagPipelineTicker, PIPELINE_STEPS } from "./RagPipelineTicker";
import { GlossaryText } from "./GlossaryText";
import { SympyBadge, SympyProofModal } from "./SympyProofModal";
import { CitationPdfModal, CitationPill } from "./CitationPdfModal";
import { DiagramSonifier } from "./DiagramSonifier";
import { db, queueTelemetry, textHash } from "@/lib/offline-db";
import { isReplayMode } from "./ReplayMode";
import type { CitationSource, LearnerNodeView } from "@/lib/api";

type Phase = "streaming" | "ready" | "insufficient" | "error";

interface ReadyState {
  quest: QuestPayload;
  cragVerdict: string | null;
  groundingScore: number | null;
  sympyPassed: boolean;
  sympyError: string | null;
  sources: CitationSource[];
  latencyMs: number;
}

interface CachedRun {
  traceSteps: string[];
  ready: ReadyState;
  savedAt: number;
}

function speakFallback(text: string, lang: string) {
  if (typeof speechSynthesis === "undefined") return;
  speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = lang.startsWith("ta") ? "ta-IN" : "en-IN";
  speechSynthesis.speak(utter);
}

export function QuestPlayer({
  campaignId,
  nodeId,
  nodeTitle,
  learner,
}: {
  campaignId: string;
  nodeId: string;
  nodeTitle: string;
  learner: LearnerNodeView | null;
}) {
  const router = useRouter();
  const [phase, setPhase] = useState<Phase>("streaming");
  const [traceSteps, setTraceSteps] = useState<string[]>([]);
  const traceRef = useRef<string[]>([]);
  const [activeStep, setActiveStep] = useState<string | null>(null);
  const [streamDetail, setStreamDetail] = useState("");
  const [ready, setReady] = useState<ReadyState | null>(null);
  const [errorMessage, setErrorMessage] = useState("");
  const [offlineMode, setOfflineMode] = useState(false);

  const [selected, setSelected] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  const [hintLevel, setHintLevel] = useState(0);
  const [submitResult, setSubmitResult] = useState<SubmitResponse | null>(null);
  const [offlineQueued, setOfflineQueued] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [tapCount, setTapCount] = useState(0);
  const [tappedTerms, setTappedTerms] = useState<string[]>([]);
  const [audioPlays, setAudioPlays] = useState(0);
  const [voiceSpeed, setVoiceSpeed] = useState(1);
  const [voiceBusy, setVoiceBusy] = useState(false);

  const [showSympy, setShowSympy] = useState(false);
  const [openCitation, setOpenCitation] = useState<CitationSource | null>(null);
  const [spawnToast, setSpawnToast] = useState<string | null>(null);
  const [tab, setTab] = useState<"lesson" | "diagram">("lesson");

  const mountedAt = useRef(Date.now());
  const challengeShownAt = useRef<number | null>(null);
  const autoReadDone = useRef(false);

  const autoRead = useRef(false);
  useEffect(() => {
    try {
      const raw = localStorage.getItem("vidyaquest-accessibility");
      autoReadDone.current = false;
      autoRead.current = raw
        ? Boolean(
            (JSON.parse(raw) as { state?: { autoReadAloud?: boolean } }).state
              ?.autoReadAloud,
          )
        : false;
    } catch {
      autoRead.current = false;
    }
  }, []);

  const pushTrace = useCallback((step: string) => {
    if (!traceRef.current.includes(step)) {
      traceRef.current = [...traceRef.current, step];
      setTraceSteps(traceRef.current);
    }
  }, []);

  const enterReady = useCallback(
    (ev: ReadyState, opts?: { cache?: boolean }) => {
      setReady(ev);
      setPhase("ready");
      setActiveStep(null);
      challengeShownAt.current = Date.now();
      autoReadDone.current = false;
      if (opts?.cache !== false) {
        try {
          const run: CachedRun = {
            traceSteps: traceRef.current,
            ready: ev,
            savedAt: Date.now(),
          };
          localStorage.setItem(`vq:last-run:${nodeId}`, JSON.stringify(run));
        } catch {
          /* storage full/private — replay just won't have this run */
        }
      }
    },
    [nodeId],
  );

  const startStream = useCallback(() => {
    setPhase("streaming");
    setTraceSteps([]);
    traceRef.current = [];
    setActiveStep(null);
    setReady(null);
    setErrorMessage("");
    setSelected(null);
    setChecked(false);
    setHintLevel(0);
    setSubmitResult(null);
    setOfflineQueued(false);
    setOfflineMode(false);
    challengeShownAt.current = null;
    autoReadDone.current = false;

    // §11.6 Replay mode — serve the last authentic cached run.
    if (isReplayMode()) {
      try {
        const raw = localStorage.getItem(`vq:last-run:${nodeId}`);
        if (!raw) {
          setErrorMessage(
            "No cached run for this node yet — play it once live, then replay (Ctrl+Shift+D).",
          );
          setPhase("error");
          return;
        }
        const run = JSON.parse(raw) as CachedRun;
        // Re-animate the ticker from the recorded trace steps.
        let i = 0;
        const tick = window.setInterval(() => {
          i += 1;
          if (i >= run.traceSteps.length) {
            window.clearInterval(tick);
            enterReady(run.ready, { cache: false });
            return;
          }
          const step = run.traceSteps[i - 1];
          if (step) pushTrace(step);
        }, 140);
      } catch {
        setErrorMessage("Cached run unreadable.");
        setPhase("error");
      }
      return;
    }

    // §11.5 Offline — serve the Dexie-cached quest.
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      void (async () => {
        const cached = await db.quests.get(nodeId);
        if (!cached) {
          setErrorMessage(
            "This quest isn't cached yet — connect once and tap “Cache for Offline”.",
          );
          setPhase("error");
          return;
        }
        setOfflineMode(true);
        traceRef.current = PIPELINE_STEPS.map((s) => s.key);
        setTraceSteps(traceRef.current);
        enterReady(
          {
            quest: cached.quest,
            cragVerdict: cached.cragVerdict,
            groundingScore: null,
            sympyPassed: true,
            sympyError: null,
            sources: cached.sources,
            latencyMs: 0,
          },
          { cache: false },
        );
      })();
      return;
    }

    void (async () => {
      try {
        for await (const ev of streamQuest(nodeId, {
          goal_text: nodeTitle,
        })) {
          if (ev.type === "trace") {
            pushTrace(ev.step);
            setActiveStep(ev.step);
            setStreamDetail(ev.detail);
          } else if (ev.type === "quest_ready") {
            enterReady({
              quest: ev.quest,
              cragVerdict: ev.crag_verdict,
              groundingScore: ev.grounding?.score ?? null,
              sympyPassed: Boolean(ev.sympy?.passed),
              sympyError: ev.sympy?.error ?? null,
              sources: ev.sources ?? [],
              latencyMs: ev.generation_latency_ms,
            });
          } else if (ev.type === "insufficient") {
            setErrorMessage(ev.message);
            setPhase("insufficient");
          } else if (ev.type === "error") {
            setErrorMessage(ev.detail || "Generation failed.");
            setPhase("error");
          }
        }
      } catch (e) {
        setErrorMessage(e instanceof Error ? e.message : "stream failed");
        setPhase("error");
      }
    })();
  }, [nodeId, nodeTitle, pushTrace, enterReady]);

  useEffect(() => {
    startStream();
  }, [startStream]);

  // Auto-read the card once when the pref is on (spec §11.3).
  useEffect(() => {
    if (phase !== "ready" || !ready || autoReadDone.current) return;
    if (!autoRead.current) return;
    autoReadDone.current = true;
    const text = [
      ready.quest.title,
      ...ready.quest.content_blocks.map((b) => b.text),
    ].join(". ");
    speakFallback(
      text,
      learner?.current_modality === "VOICE_ANALOGY" ? "ta" : "en",
    );
  }, [phase, ready, learner]);

  const challenge: Challenge | null = ready?.quest.challenge ?? null;
  const options = challenge?.options ?? [];

  const onGlossaryTap = useCallback((term: string) => {
    setTapCount((c) => c + 1);
    setTappedTerms((prev) => (prev.includes(term) ? prev : [...prev, term]));
  }, []);

  const playVoice = useCallback(async () => {
    if (!ready) return;
    setAudioPlays((c) => c + 1);
    setVoiceBusy(true);
    const nativePct = learner?.current_code_mix_pct ?? 70;
    const primary =
      ready.quest.content_blocks[0]?.text_en ??
      ready.quest.content_blocks[0]?.text ??
      ready.quest.title;
    const text =
      nativePct >= 50
        ? (ready.quest.content_blocks[0]?.text ?? primary)
        : primary;
    const lang = nativePct >= 50 ? "ta" : "en";
    try {
      if (typeof navigator !== "undefined" && !navigator.onLine) {
        // Offline: play the blob cached by the download button, else speech.
        const blob = await db.audio.get(textHash(text.slice(0, 400)));
        if (blob) {
          const url = URL.createObjectURL(blob.blob);
          const audio = new Audio(url);
          audio.playbackRate = voiceSpeed;
          await audio.play();
          URL.revokeObjectURL(url);
        } else {
          speakFallback(text, lang);
        }
        return;
      }
      const res = await tts(text, lang);
      if (res.url) {
        const audio = new Audio(res.url);
        audio.playbackRate = voiceSpeed;
        await audio.play();
      } else {
        speakFallback(text, lang);
      }
    } catch {
      speakFallback(text, lang);
    } finally {
      setVoiceBusy(false);
    }
  }, [ready, learner, voiceSpeed]);

  const checkAnswer = useCallback(async () => {
    if (!challenge || !selected || checked || submitting || !ready) return;
    setChecked(true);
    setSubmitting(true);
    const option = options.find((o) => o.id === selected);
    const isCorrect = selected === challenge.correct_option_id;
    const body = {
      is_correct: isCorrect,
      selected_option_id: selected,
      misconception_tag: isCorrect ? null : (option?.misconception_tag ?? null),
      response_time_ms: Math.max(
        0,
        Date.now() - (challengeShownAt.current ?? Date.now()),
      ),
      dwell_time_ms: Math.max(0, Date.now() - mountedAt.current),
      expected_time_ms:
        (ready.quest as { expected_time_ms?: number }).expected_time_ms ??
        35000,
      translate_tap_count: tapCount,
      translated_terms: tappedTerms,
      audio_replay_count: audioPlays,
      hint_level_used: hintLevel,
      modality_shown: learner?.current_modality ?? "TEXT",
    };
    try {
      const questId = ready.quest.quest_id ?? "";
      // §11.5 Offline MCQ grading: grade locally, queue telemetry.
      if (typeof navigator !== "undefined" && !navigator.onLine) {
        if (questId) {
          await queueTelemetry(
            questId,
            body as unknown as Record<string, unknown>,
          );
        }
        setOfflineQueued(true);
        return;
      }
      const res = await submitQuest(questId, body);
      setSubmitResult(res);
      window.dispatchEvent(new CustomEvent("vq:adaptation"));
      const spawned = res.mutated_nodes.find(
        (m) => m.type === "SPAWN_SIDE_QUEST",
      );
      if (spawned) {
        setSpawnToast(
          `New Side-Quest spawned: ${spawned.node?.title_en ?? "remediation"}!`,
        );
        window.setTimeout(() => setSpawnToast(null), 6000);
      }
    } catch (e) {
      setErrorMessage(e instanceof Error ? e.message : "submit failed");
    } finally {
      setSubmitting(false);
    }
  }, [
    challenge,
    selected,
    checked,
    submitting,
    ready,
    options,
    tapCount,
    tappedTerms,
    audioPlays,
    hintLevel,
    learner,
  ]);

  const celebration = useMemo(() => {
    if (!submitResult) return null;
    return submitResult.bkt_update.mastery_state;
  }, [submitResult]);

  if (phase === "streaming") {
    return (
      <div className="flex flex-col gap-4" aria-live="polite">
        <BackLink campaignId={campaignId} />
        <h1 className="text-2xl font-bold">{nodeTitle}</h1>
        <div className="rounded-2xl border border-indigo-100 bg-indigo-50/60 p-4">
          <p className="mb-3 flex items-center gap-2 text-sm font-semibold text-indigo-900">
            <RefreshCw size={15} className="animate-spin" aria-hidden />
            Generating your quest with Verified Graph-CRAG…
          </p>
          <RagPipelineTicker traceSteps={traceSteps} activeStep={activeStep} />
          {streamDetail && (
            <p className="mt-2 text-xs text-indigo-700/80">{streamDetail}</p>
          )}
        </div>
      </div>
    );
  }

  if (phase === "insufficient" || phase === "error") {
    return (
      <div className="flex flex-col gap-4">
        <BackLink campaignId={campaignId} />
        <div
          role="alert"
          className="rounded-2xl border border-rose-200 bg-rose-50 p-6"
        >
          <h1 className="text-lg font-bold text-rose-900">
            {phase === "insufficient"
              ? "No verified sources yet"
              : "Quest generation hit a snag"}
          </h1>
          <p className="mt-2 text-sm text-rose-800">{errorMessage}</p>
          <div className="mt-4 flex gap-3">
            <button
              type="button"
              onClick={startStream}
              className="rounded-full bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-500"
            >
              Try again
            </button>
            <button
              type="button"
              onClick={() => router.push(`/campaign/${campaignId}`)}
              className="rounded-full border border-rose-300 px-4 py-2 text-sm font-semibold text-rose-900"
            >
              Back to skill tree
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!ready) return null;
  const q = ready.quest;

  return (
    <div className="flex flex-col gap-5">
      <BackLink campaignId={campaignId} />

      {offlineMode && (
        <p
          role="status"
          className="flex items-center gap-2 rounded-xl bg-slate-800 px-4 py-2.5 text-sm font-bold text-white"
        >
          <WifiOff size={15} aria-hidden />
          Offline — showing your cached quest. Answers queue and sync on
          reconnect.
        </p>
      )}

      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold leading-tight">{q.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            {ready.cragVerdict && (
              <span className="rounded-full bg-slate-100 px-2 py-0.5 font-semibold">
                CRAG: {ready.cragVerdict}
              </span>
            )}
            {ready.groundingScore != null && (
              <span className="rounded-full bg-slate-100 px-2 py-0.5 font-semibold">
                Grounding {ready.groundingScore.toFixed(2)}
              </span>
            )}
            <SympyBadge
              passed={ready.sympyPassed}
              script={challenge?.sympy_script ?? null}
              error={ready.sympyError}
              onOpen={() => setShowSympy(true)}
            />
            <span className="rounded-full bg-slate-100 px-2 py-0.5 font-semibold">
              {ready.latencyMs} ms
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <label className="flex items-center gap-1 text-xs text-slate-600">
            Speed
            <select
              aria-label="Voice playback speed"
              value={voiceSpeed}
              onChange={(e) => setVoiceSpeed(Number(e.target.value))}
              className="rounded border border-slate-300 px-1.5 py-1 text-xs"
            >
              <option value={0.75}>0.75×</option>
              <option value={1}>1×</option>
              <option value={1.25}>1.25×</option>
            </select>
          </label>
          <button
            type="button"
            onClick={() => void playVoice()}
            disabled={voiceBusy}
            className="inline-flex items-center gap-2 rounded-full bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-60"
            aria-label="Play native voice narration"
          >
            {voiceBusy ? (
              <Volume2 size={16} className="animate-pulse" aria-hidden />
            ) : (
              <Play size={16} aria-hidden />
            )}
            Play Native Voice
          </button>
        </div>
      </header>

      {/* Lesson / Diagram tabs (§11.2.4) */}
      <div role="tablist" aria-label="Quest views" className="flex gap-2">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "lesson"}
          onClick={() => setTab("lesson")}
          className={[
            "rounded-full px-4 py-2 text-sm font-bold",
            tab === "lesson"
              ? "bg-indigo-600 text-white"
              : "bg-slate-100 text-slate-700 hover:bg-slate-200",
          ].join(" ")}
        >
          Lesson
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "diagram"}
          onClick={() => setTab("diagram")}
          className={[
            "rounded-full px-4 py-2 text-sm font-bold",
            tab === "diagram"
              ? "bg-indigo-600 text-white"
              : "bg-slate-100 text-slate-700 hover:bg-slate-200",
          ].join(" ")}
        >
          🔊 Diagram Explorer
        </button>
      </div>

      {tab === "diagram" && <DiagramSonifier />}

      {tab === "lesson" && (
        <>
          {q.warning && (
            <p className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm font-medium text-amber-900">
              {q.warning}
            </p>
          )}

          {/* Content blocks */}
          <section aria-label="Lesson" className="space-y-4">
            {q.content_blocks.map((block: ContentBlock) => (
              <article
                key={block.block_id}
                className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
              >
                <GlossaryText text={block.text} onTap={onGlossaryTap} />
                <div className="mt-3 flex flex-wrap items-center gap-1.5">
                  {block.source_chunk_ids.map((cid) => {
                    const source = ready.sources.find((s) => s.chunk_id === cid);
                    if (!source) return null;
                    return (
                      <CitationPill
                        key={cid}
                        source={source}
                        onOpen={() => setOpenCitation(source)}
                      />
                    );
                  })}
                </div>
              </article>
            ))}
          </section>

          {/* Challenge */}
          {challenge && (
            <section
              aria-label="Challenge"
              className="rounded-2xl border-2 border-indigo-200 bg-white p-5 shadow-sm"
            >
              <h2 className="mb-1 text-lg font-bold">{challenge.prompt}</h2>
              <p className="mb-3 text-xs text-slate-500">
                Pick one answer — hints are allowed, they just cost a little XP.
              </p>

              {hintLevel < 3 && !checked && (
                <button
                  type="button"
                  onClick={() => setHintLevel((h) => h + 1)}
                  className="mb-3 inline-flex items-center gap-1.5 rounded-full border border-amber-300 bg-amber-50 px-3 py-1.5 text-sm font-semibold text-amber-900 hover:bg-amber-100"
                >
                  <Lightbulb size={14} aria-hidden />
                  Hint {hintLevel + 1} of 3
                </button>
              )}
              {hintLevel > 0 && (
                <ul className="mb-4 space-y-1 rounded-xl bg-amber-50 p-3 text-sm text-amber-950">
                  {challenge.hints.slice(0, hintLevel).map((h, i) => (
                    <li key={i}>💡 {h}</li>
                  ))}
                </ul>
              )}

              <fieldset disabled={checked || submitting}>
                <legend className="sr-only">Answer options</legend>
                <div className="grid gap-2">
                  {options.map((opt) => {
                    const isPicked = selected === opt.id;
                    const isCorrect = opt.id === challenge.correct_option_id;
                    const state = checked
                      ? isCorrect
                        ? "border-emerald-500 bg-emerald-50"
                        : isPicked
                          ? "border-rose-500 bg-rose-50"
                          : "border-slate-200"
                      : isPicked
                        ? "border-indigo-500 bg-indigo-50"
                        : "border-slate-200 hover:border-indigo-300";
                    return (
                      <label
                        key={opt.id}
                        className={[
                          "flex cursor-pointer items-start gap-3 rounded-xl border-2 p-3 transition-colors",
                          state,
                        ].join(" ")}
                      >
                        <input
                          type="radio"
                          name="answer"
                          value={opt.id}
                          checked={isPicked}
                          onChange={() => setSelected(opt.id)}
                          className="mt-1 accent-indigo-600"
                        />
                        <span className="flex-1 text-sm font-medium text-slate-800">
                          <b className="mr-2">{opt.id}.</b>
                          {opt.label}
                        </span>
                        {checked && isCorrect && (
                          <CheckCircle2
                            size={18}
                            aria-hidden
                            className="text-emerald-600"
                          />
                        )}
                        {checked && isPicked && !isCorrect && (
                          <XCircle
                            size={18}
                            aria-hidden
                            className="text-rose-600"
                          />
                        )}
                      </label>
                    );
                  })}
                </div>
              </fieldset>

              {!checked && (
                <button
                  type="button"
                  onClick={() => void checkAnswer()}
                  disabled={!selected || submitting}
                  className="mt-4 rounded-full bg-indigo-600 px-6 py-2.5 font-semibold text-white hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {submitting ? "Checking…" : "Check my answer"}
                </button>
              )}

              {checked && offlineQueued && (
                <div
                  aria-live="polite"
                  className="mt-4 rounded-xl bg-slate-100 p-4 text-sm text-slate-800"
                >
                  <p className="flex items-center gap-2 font-bold">
                    <WifiOff size={16} aria-hidden />
                    Answer queued for sync
                  </p>
                  <p className="mt-1.5">
                    {selected === challenge.correct_option_id
                      ? "Looks right! "
                      : (options.find((o) => o.id === selected)?.feedback ?? "") +
                        " "}
                    BKT/XP/side-quest effects apply automatically when you&apos;re
                    back online.
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => router.push(`/campaign/${campaignId}`)}
                      className="rounded-full border border-slate-400 px-4 py-2 text-xs font-bold"
                    >
                      Back to skill tree
                    </button>
                  </div>
                </div>
              )}

              {checked && submitResult && (
                <div
                  aria-live="polite"
                  className={[
                    "mt-4 rounded-xl p-4 text-sm",
                    selected === challenge.correct_option_id
                      ? "bg-emerald-50 text-emerald-900"
                      : "bg-rose-50 text-rose-900",
                  ].join(" ")}
                >
                  <p className="flex items-center gap-2 font-bold">
                    {selected === challenge.correct_option_id ? (
                      <>
                        <CheckCircle2 size={16} aria-hidden /> Correct! +
                        {submitResult.xp_earned} XP
                      </>
                    ) : (
                      <>
                        <XCircle size={16} aria-hidden /> Not yet — here&apos;s
                        why
                      </>
                    )}
                  </p>
                  <p className="mt-1.5">
                    {options.find((o) => o.id === selected)?.feedback}
                  </p>
                  <p className="mt-2 text-xs opacity-80">
                    LA-BKT mastery{" "}
                    {(submitResult.bkt_update.before * 100).toFixed(0)}% →{" "}
                    {(submitResult.bkt_update.after * 100).toFixed(0)}% · Shield
                    HP {submitResult.fsrs_update.shield_hp}% (
                    {submitResult.fsrs_update.shield_state})
                    {celebration === "MASTERED" && " · Concept MASTERED 🛡️"}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={startStream}
                      className="rounded-full bg-indigo-600 px-4 py-2 text-xs font-bold text-white hover:bg-indigo-500"
                    >
                      <RefreshCw size={12} aria-hidden className="mr-1 inline" />
                      Another card
                    </button>
                    <button
                      type="button"
                      onClick={() => router.push(`/campaign/${campaignId}`)}
                      className="rounded-full border border-indigo-300 px-4 py-2 text-xs font-bold text-indigo-800"
                    >
                      Back to skill tree
                    </button>
                  </div>
                </div>
              )}
            </section>
          )}
        </>
      )}

      {spawnToast && (
        <div
          role="status"
          className="vq-toast fixed left-1/2 top-20 z-50 -translate-x-1/2 rounded-full bg-amber-400 px-5 py-3 text-sm font-bold text-amber-950 shadow-xl"
        >
          <Sparkles size={15} aria-hidden className="mr-1 inline" />
          {spawnToast}
        </div>
      )}

      {showSympy && (
        <SympyProofModal
          passed={ready.sympyPassed}
          script={challenge?.sympy_script ?? null}
          error={ready.sympyError}
          onClose={() => setShowSympy(false)}
        />
      )}
      {openCitation && (
        <CitationPdfModal
          source={openCitation}
          onClose={() => setOpenCitation(null)}
        />
      )}
    </div>
  );
}

function BackLink({ campaignId }: { campaignId: string }) {
  const router = useRouter();
  return (
    <button
      type="button"
      onClick={() => router.push(`/campaign/${campaignId}`)}
      className="inline-flex w-fit items-center gap-1.5 text-sm font-semibold text-indigo-700 hover:underline"
    >
      <ArrowLeft size={15} aria-hidden />
      Skill tree
    </button>
  );
}
