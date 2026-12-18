/**
 * Feynman Voice Boss Arena (spec §11.2) — animated boss + 100 HP bar +
 * 4 concept checklist orbs, push-to-talk (MediaRecorder → server STT with
 * graceful text fallback), live transcript, NPC Socratic reply + voice,
 * and the victory loot card (spec §6.5).
 */
"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  Crown,
  Mic,
  Play,
  Send,
  Swords,
  Trophy,
} from "lucide-react";
import {
  bossStart,
  bossTurn,
  bossTurnAudio,
  type BossChecklistItem,
  type BossStartResponse,
  type BossTurnResponse,
} from "@/lib/api";

const GRADE_STYLE: Record<string, string> = {
  COVERED: "border-emerald-500 bg-emerald-100 text-emerald-900",
  PARTIAL: "border-amber-500 bg-amber-100 text-amber-900",
  MISSING: "border-slate-300 bg-slate-100 text-slate-500",
  MISCONCEPTION: "border-rose-500 bg-rose-100 text-rose-900",
};

export function FeynmanBossArena({
  campaignId,
  nodeId,
  nodeTitle,
}: {
  campaignId: string;
  nodeId: string;
  nodeTitle: string;
}) {
  const router = useRouter();
  const [start, setStart] = useState<BossStartResponse | null>(null);
  const [checklist, setChecklist] = useState<BossChecklistItem[]>([]);
  const [hp, setHp] = useState(100);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [transcript, setTranscript] = useState("");
  const [history, setHistory] = useState<
    Array<{ who: "you" | "boss"; text: string; audio?: string | null }>
  >([]);
  const [turning, setTurning] = useState(false);
  const [recording, setRecording] = useState(false);
  const [status, setStatus] = useState<string>("IN_PROGRESS");
  const [victory, setVictory] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  const init = useCallback(async () => {
    try {
      const res = await bossStart(nodeId);
      setStart(res);
      setChecklist(res.checklist);
      setHp(res.boss_hp);
      setSessionId(res.session.id);
      setStatus(res.session.status);
    } catch (e) {
      setError(e instanceof Error ? e.message : "failed to start boss fight");
    }
  }, [nodeId]);

  useEffect(() => {
    void init();
  }, [init]);

  async function takeTurn(text: string, file?: Blob) {
    if (!sessionId || turning || !text.trim()) return;
    setTurning(true);
    setError(null);
    setHistory((h) => [...h, { who: "you", text }]);
    try {
      const res: BossTurnResponse = file
        ? await bossTurnAudio(sessionId, file, "answer.webm")
        : await bossTurn(sessionId, text);
      setHp(res.boss_hp_remaining);
      setStatus(res.status);
      setChecklist((prev) =>
        prev.map((item) => {
          const upd = res.checklist_updates.find((u) => u.id === item.id);
          return upd ? { ...item, grade: upd.grade, note: upd.note } : item;
        }),
      );
      setHistory((h) => [
        ...h,
        { who: "boss", text: res.npc_reply_text, audio: res.npc_reply_audio_url },
      ]);
      if (res.status === "VICTORY") setVictory(res.victory ?? {});
      setTranscript("");
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message.includes("422")
            ? "Voice input unavailable on the server — type your answer instead."
            : e.message
          : "turn failed",
      );
    } finally {
      setTurning(false);
    }
  }

  async function pushToTalk() {
    if (recording) {
      recorderRef.current?.stop();
      return;
    }
    if (typeof MediaRecorder === "undefined") {
      setError("Microphone recording unsupported here — type your answer.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      chunksRef.current = [];
      rec.ondataavailable = (e) => chunksRef.current.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: "audio/webm" });
        setRecording(false);
        // Server STT may be unavailable → caller shows the text fallback.
        void takeTurn(transcript || " ", blob).catch(() => {
          setError(
            "Voice transcription unavailable — type your answer instead.",
          );
        });
      };
      recorderRef.current = rec;
      rec.start();
      setRecording(true);
      setError(null);
    } catch {
      setError("Microphone permission denied — type your answer instead.");
    }
  }

  const covered = checklist.filter((c) => c.grade === "COVERED").length;
  const canSpeak =
    status === "IN_PROGRESS" || status === "RETRY";

  if (error && !start) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-rose-900" role="alert">
        {error}
      </div>
    );
  }

  if (!start) {
    return (
      <p className="text-slate-600" aria-live="polite">
        Summoning the Feynman Boss…
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <button
        type="button"
        onClick={() => router.push(`/campaign/${campaignId}`)}
        className="inline-flex w-fit items-center gap-1.5 text-sm font-semibold text-indigo-700 hover:underline"
      >
        <ArrowLeft size={15} aria-hidden />
        Skill tree
      </button>

      <header className="rounded-2xl border-2 border-purple-300 bg-gradient-to-r from-purple-50 to-fuchsia-50 p-5">
        <div className="flex items-center gap-4">
          <span
            className="flex h-16 w-16 items-center justify-center rounded-2xl bg-purple-600 text-white shadow-lg"
            aria-hidden
          >
            <Crown size={30} />
          </span>
          <div className="flex-1">
            <h1 className="flex items-center gap-2 text-xl font-bold text-purple-950">
              <Swords size={18} aria-hidden />
              Feynman Boss — {nodeTitle}
            </h1>
            <div
              className="mt-2 h-5 w-full overflow-hidden rounded-full bg-white/70 ring-2 ring-purple-300"
              role="progressbar"
              aria-label="Boss health"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={hp}
            >
              <div
                className="h-full rounded-full bg-gradient-to-r from-rose-500 to-purple-600 transition-all duration-700"
                style={{ width: `${hp}%` }}
              />
            </div>
            <p className="mt-1 text-xs font-semibold text-purple-900">
              {hp} / 100 HP · Round {start.session.round_num} of{" "}
              {start.max_rounds} · Explain like I&apos;m five — in your own
              words.
            </p>
          </div>
        </div>

        <ul className="mt-4 grid gap-2 sm:grid-cols-2" aria-label="Concept checklist">
          {checklist.map((item) => (
            <li
              key={item.id}
              className={[
                "flex items-center gap-2 rounded-xl border-2 px-3 py-2 text-sm font-medium transition-colors",
                GRADE_STYLE[item.grade ?? "MISSING"] ?? GRADE_STYLE.MISSING,
              ].join(" ")}
            >
              <span
                aria-hidden
                className={[
                  "h-3 w-3 shrink-0 rounded-full ring-2 ring-white",
                  item.grade === "COVERED"
                    ? "bg-emerald-500"
                    : item.grade === "PARTIAL"
                      ? "bg-amber-500"
                      : item.grade === "MISCONCEPTION"
                        ? "bg-rose-500"
                        : "bg-slate-300",
                ].join(" ")}
              />
              <span className="flex-1">{item.concept}</span>
              {item.note && (
                <span className="text-[10px] italic opacity-75">{item.note}</span>
              )}
            </li>
          ))}
        </ul>
        <p className="mt-2 text-xs font-semibold text-purple-900">
          {covered}/4 key ideas covered
        </p>
      </header>

      {/* Transcript */}
      <ol
        aria-label="Conversation transcript"
        className="max-h-72 space-y-3 overflow-y-auto rounded-2xl border border-slate-200 bg-white p-4"
      >
        {history.length === 0 && (
          <li className="text-sm text-slate-500">
            Start by explaining one idea in simple words — Tamil, Tanglish or
            English all count.
          </li>
        )}
        {history.map((h, i) => (
          <li
            key={i}
            className={[
              "max-w-[85%] rounded-2xl px-4 py-2.5 text-sm",
              h.who === "you"
                ? "ml-auto bg-indigo-600 text-white"
                : "bg-slate-100 text-slate-800",
            ].join(" ")}
          >
            <span className="mb-1 block text-[10px] font-bold uppercase opacity-70">
              {h.who === "you" ? "You" : "Boss"}
            </span>
            {h.text}
            {h.who === "boss" && h.audio && (
              <button
                type="button"
                onClick={() => new Audio(h.audio ?? "").play()}
                className="mt-2 flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-xs font-bold text-purple-800 shadow"
                aria-label="Play boss reply voice"
              >
                <Play size={11} aria-hidden /> Listen
              </button>
            )}
          </li>
        ))}
      </ol>

      {status === "VICTORY" && victory ? (
        <section
          aria-label="Victory loot"
          className="rounded-2xl border-2 border-emerald-400 bg-emerald-50 p-6 text-center"
        >
          <Trophy size={36} aria-hidden className="mx-auto text-emerald-600" />
          <h2 className="mt-2 text-xl font-bold text-emerald-900">
            VICTORY — Feynman mastered!
          </h2>
          <ul className="mx-auto mt-3 max-w-md space-y-1 text-sm text-emerald-900">
            {Object.entries(victory).map(([k, v]) => (
              <li key={k} className="rounded-lg bg-white/70 px-3 py-1.5">
                <b className="capitalize">{k.replace(/_/g, " ")}:</b>{" "}
                {String(v)}
              </li>
            ))}
          </ul>
          <button
            type="button"
            onClick={() => router.push(`/campaign/${campaignId}`)}
            className="mt-4 rounded-full bg-emerald-600 px-6 py-2.5 font-bold text-white hover:bg-emerald-500"
          >
            Claim loot &amp; return
          </button>
        </section>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void takeTurn(transcript);
          }}
          className="rounded-2xl border border-slate-200 bg-white p-4"
        >
          <label
            htmlFor="boss-answer"
            className="mb-2 block text-sm font-semibold text-slate-700"
          >
            Your explanation
          </label>
          <div className="flex flex-wrap gap-2">
            <textarea
              id="boss-answer"
              value={transcript}
              onChange={(e) => setTranscript(e.target.value)}
              disabled={!canSpeak || turning}
              rows={2}
              placeholder="e.g. இரண்டு resistor-கள் parallel-ல connect பண்ணா resistance குறையும், because current gets two paths…"
              className="min-h-16 flex-1 rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500"
            />
            <div className="flex flex-col gap-2">
              <button
                type="button"
                onClick={() => void pushToTalk()}
                disabled={!canSpeak || turning}
                aria-pressed={recording}
                aria-label={
                  recording ? "Stop recording" : "Push to talk — record answer"
                }
                className={[
                  "flex h-12 w-12 items-center justify-center rounded-full text-white shadow-md transition-colors",
                  recording
                    ? "bg-rose-600 animate-pulse"
                    : "bg-indigo-600 hover:bg-indigo-500",
                  "disabled:opacity-40",
                ].join(" ")}
              >
                <Mic size={20} aria-hidden />
              </button>
              <button
                type="submit"
                disabled={!canSpeak || turning || !transcript.trim()}
                aria-label="Send explanation"
                className="flex h-12 w-12 items-center justify-center rounded-full bg-purple-600 text-white shadow-md hover:bg-purple-500 disabled:opacity-40"
              >
                <Send size={18} aria-hidden />
              </button>
            </div>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Type or push-to-talk — either works. The grader checks all 4 key
            ideas against your words.
          </p>
          {error && (
            <p role="alert" className="mt-2 text-xs font-semibold text-rose-600">
              {error}
            </p>
          )}
        </form>
      )}
    </div>
  );
}
