/**
 * Hidden Demo Replay fallback (spec §11.6) — `Ctrl+Shift+D` toggles a
 * subtle banner `[REPLAY MODE - CACHED REAL RUN]` and the QuestPlayer
 * replays the last authentic run cached in localStorage. Honest and
 * transparent: never pretends a dead API is live.
 */
"use client";

import { useEffect, useState } from "react";
import { History } from "lucide-react";

const FLAG = "vidyaquest-replay";
const CHANGED = "vq:replay-changed";

export function isReplayMode(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return localStorage.getItem(FLAG) === "on";
  } catch {
    return false;
  }
}

export function setReplayMode(on: boolean): void {
  try {
    localStorage.setItem(FLAG, on ? "on" : "off");
  } catch {
    /* private mode */
  }
  window.dispatchEvent(new CustomEvent(CHANGED));
}

export function ReplayMode() {
  const [on, setOn] = useState(false);

  useEffect(() => {
    setOn(isReplayMode());
    function onKey(e: KeyboardEvent) {
      if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "d") {
        e.preventDefault();
        const next = !isReplayMode();
        setReplayMode(next);
        setOn(next);
      }
    }
    function onChange() {
      setOn(isReplayMode());
    }
    window.addEventListener("keydown", onKey);
    window.addEventListener(CHANGED, onChange);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener(CHANGED, onChange);
    };
  }, []);

  if (!on) return null;
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2 bg-slate-800 px-4 py-1.5 text-center text-xs font-bold uppercase tracking-wider text-amber-300"
    >
      <History size={13} aria-hidden />
      Replay mode — cached real run (Ctrl+Shift+D to exit)
    </div>
  );
}
