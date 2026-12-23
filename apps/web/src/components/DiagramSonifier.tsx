/**
 * Interactive Diagram Sonifier (spec §11.4, Phase 5) — SVG parallel-circuit
 * explorer with Web Audio: a 3-second frequency sweep across the trace
 * (220→880 Hz exponential, stereo-panned), bell chimes at junctions, and
 * spoken component labels on focus. Fully offline — no network calls.
 */
"use client";

import { useCallback, useEffect, useRef, useState } from "react";

interface DiagramNode {
  id: string;
  label: string;
  speak: string;
  x: number;
  y: number;
  tone: { freq: number; type: OscillatorType };
}

/** Parallel circuit: battery (left), R1 + R2 hanging between the rails. */
const NODES: DiagramNode[] = [
  {
    id: "bat",
    label: "12 V",
    speak: "Node V, 12 volt battery, drives the circuit",
    x: 60,
    y: 170,
    tone: { freq: 220, type: "sawtooth" },
  },
  {
    id: "j1",
    label: "A",
    speak: "Junction A, current splits into two branches here",
    x: 210,
    y: 70,
    tone: { freq: 880, type: "triangle" },
  },
  {
    id: "r1",
    label: "R1 6Ω",
    speak: "Node R1, 6 ohm resistor, connected in parallel to R2",
    x: 330,
    y: 70,
    tone: { freq: 440, type: "square" },
  },
  {
    id: "r2",
    label: "R2 6Ω",
    speak: "Node R2, 6 ohm resistor, connected in parallel to R1",
    x: 330,
    y: 270,
    tone: { freq: 392, type: "square" },
  },
  {
    id: "j2",
    label: "B",
    speak: "Junction B, the two branches recombine here",
    x: 460,
    y: 170,
    tone: { freq: 880, type: "triangle" },
  },
];

function useAudio() {
  const ctxRef = useRef<AudioContext | null>(null);
  const ctx = useCallback(() => {
    if (!ctxRef.current) {
      const Ctor =
        window.AudioContext ??
        (window as unknown as { webkitAudioContext?: typeof AudioContext })
          .webkitAudioContext;
      if (Ctor) ctxRef.current = new Ctor();
    }
    void ctxRef.current?.resume();
    return ctxRef.current;
  }, []);
  useEffect(
    () => () => {
      void ctxRef.current?.close();
      ctxRef.current = null;
    },
    [],
  );
  return ctx;
}

function speak(text: string) {
  if (typeof speechSynthesis === "undefined") return;
  speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = "en-IN";
  speechSynthesis.speak(utter);
}

export function DiagramSonifier() {
  const getCtx = useAudio();
  const [active, setActive] = useState(0);
  const [sweeping, setSweeping] = useState(false);
  const [sweepError, setSweepError] = useState<string | null>(null);
  const refs = useRef<Array<SVGGElement | null>>([]);

  const playTone = useCallback(
    (node: DiagramNode) => {
      const ac = getCtx();
      if (!ac) {
        setSweepError("Web Audio unavailable — labels still speak.");
        return;
      }
      const osc = ac.createOscillator();
      const gain = ac.createGain();
      osc.type = node.tone.type;
      osc.frequency.value = node.tone.freq;
      gain.gain.setValueAtTime(0.0001, ac.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.25, ac.currentTime + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + 0.35);
      osc.connect(gain).connect(ac.destination);
      osc.start();
      osc.stop(ac.currentTime + 0.4);
      speak(node.speak);
    },
    [getCtx],
  );

  /** 3-second sweep: freq = 220·4ᵗ across the trace, panned −0.8 → +0.8. */
  const playSweep = useCallback(() => {
    const ac = getCtx();
    if (!ac) {
      setSweepError("Web Audio unavailable in this browser.");
      return;
    }
    setSweepError(null);
    setSweeping(true);
    const duration = 3;
    const now = ac.currentTime;
    const osc = ac.createOscillator();
    const panner = ac.createStereoPanner();
    const gain = ac.createGain();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(220, now);
    osc.frequency.exponentialRampToValueAtTime(880, now + duration);
    panner.pan.setValueAtTime(-0.8, now);
    panner.pan.linearRampToValueAtTime(0.8, now + duration);
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(0.2, now + 0.15);
    gain.gain.setValueAtTime(0.2, now + duration - 0.3);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);
    osc.connect(panner).connect(gain).connect(ac.destination);
    osc.start(now);
    osc.stop(now + duration + 0.05);

    // Bell chime when the sweep crosses junction B (midpoint).
    const chimeAt = now + duration / 2;
    const chime = ac.createOscillator();
    const chimeGain = ac.createGain();
    chime.type = "sine";
    chime.frequency.value = 880;
    chimeGain.gain.setValueAtTime(0.0001, chimeAt);
    chimeGain.gain.exponentialRampToValueAtTime(0.3, chimeAt + 0.02);
    chimeGain.gain.exponentialRampToValueAtTime(0.0001, chimeAt + 0.5);
    chime.connect(chimeGain).connect(ac.destination);
    chime.start(chimeAt);
    chime.stop(chimeAt + 0.55);

    window.setTimeout(() => setSweeping(false), duration * 1000);
  }, [getCtx]);

  function onKeyDown(e: React.KeyboardEvent, i: number) {
    const forward = e.key === "ArrowRight" || e.key === "ArrowDown";
    const back = e.key === "ArrowLeft" || e.key === "ArrowUp";
    if (!forward && !back) return;
    e.preventDefault();
    const next = (i + (forward ? 1 : NODES.length - 1)) % NODES.length;
    setActive(next);
    refs.current[next]?.focus();
  }

  return (
    <section
      aria-label="Interactive circuit diagram explorer"
      className="rounded-2xl border border-slate-200 bg-white p-5"
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold">Diagram Explorer — Parallel circuit</h2>
          <p className="text-xs text-slate-500">
            Tab into a component to hear its label · arrow keys step through ·
            every sound is synthesized locally (works offline).
          </p>
        </div>
        <button
          type="button"
          onClick={playSweep}
          disabled={sweeping}
          className="rounded-full bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-60"
          aria-label="Play audio sweep across the circuit trace"
        >
          {sweeping ? "Sweeping…" : "▶ Play Audio Sweep (3s)"}
        </button>
      </div>

      <svg
        viewBox="0 0 540 340"
        className="w-full max-w-xl rounded-lg bg-slate-50"
        role="group"
        aria-label="Parallel circuit schematic"
      >
        {/* rails */}
        <path
          d="M60 170 L60 70 L460 70 L460 170"
          fill="none"
          stroke="#334155"
          strokeWidth="3"
        />
        <path
          d="M60 170 L60 270 L460 270 L460 170"
          fill="none"
          stroke="#334155"
          strokeWidth="3"
        />
        {/* battery symbol */}
        <line x1="45" y1="150" x2="75" y2="150" stroke="#334155" strokeWidth="4" />
        <line x1="52" y1="190" x2="68" y2="190" stroke="#334155" strokeWidth="4" />
        {/* resistors */}
        <rect x="310" y="55" width="40" height="30" fill="#e2e8f0" stroke="#334155" strokeWidth="2.5" />
        <rect x="310" y="255" width="40" height="30" fill="#e2e8f0" stroke="#334155" strokeWidth="2.5" />

        {NODES.map((node, i) => (
          <g
            key={node.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            tabIndex={i === active ? 0 : -1}
            role="button"
            aria-label={node.speak}
            className="cursor-pointer focus:outline-none"
            onClick={() => {
              setActive(i);
              playTone(node);
            }}
            onFocus={() => setActive(i)}
            onKeyDown={(e) => onKeyDown(e, i)}
          >
            <circle
              cx={node.x}
              cy={node.y}
              r={18}
              fill={i === active ? "#4f46e5" : "#fff"}
              stroke="#4f46e5"
              strokeWidth="3"
            />
            <text
              x={node.x}
              y={node.y + 4}
              textAnchor="middle"
              fontSize="11"
              fontWeight="700"
              fill={i === active ? "#fff" : "#1e293b"}
              pointerEvents="none"
            >
              {node.label}
            </text>
            <title>{node.speak}</title>
          </g>
        ))}

        <text x="270" y="325" textAnchor="middle" fontSize="12" fill="#64748b">
          1/Rp = 1/R1 + 1/R2 → Rp = 3 Ω
        </text>
      </svg>

      {sweepError && (
        <p role="alert" className="mt-2 text-xs font-semibold text-rose-600">
          {sweepError}
        </p>
      )}
      <p aria-live="polite" className="mt-2 text-xs text-slate-500">
        {sweeping
          ? "Playing frequency sweep 220 Hz → 880 Hz across the trace…"
          : `Active component: ${NODES[active]?.label ?? ""}`}
      </p>
    </section>
  );
}
