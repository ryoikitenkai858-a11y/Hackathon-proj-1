/**
 * Custom React Flow node (spec §11.1 node-state visuals):
 * LOCKED muted+lock · UNLOCKED indigo pulse · STRUGGLING coral ring +
 * badge · SIDE_QUEST amber dashed + glow-in · MASTERED emerald shield HP
 * ring · BOSS crown hexagon with HP preview.
 */
"use client";

import {
  Handle,
  Position,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import {
  Lock,
  Shield,
  Crown,
  Sparkles,
  AlertTriangle,
  Swords,
} from "lucide-react";
import type { SkillNode } from "@/lib/api";

export type VqNodeData = {
  node: SkillNode;
  spawned: boolean;
};

export type VqFlowNode = Node<VqNodeData>;

function HpRing({ hp }: { hp: number }) {
  const clamped = Math.max(0, Math.min(100, hp));
  const r = 16;
  const c = 2 * Math.PI * r;
  return (
    <span className="relative inline-flex h-10 w-10 items-center justify-center">
      <svg viewBox="0 0 40 40" className="absolute inset-0 -rotate-90" aria-hidden>
        <circle
          cx="20"
          cy="20"
          r={r}
          fill="none"
          strokeWidth="4"
          className="stroke-slate-200"
        />
        <circle
          cx="20"
          cy="20"
          r={r}
          fill="none"
          strokeWidth="4"
          strokeLinecap="round"
          className="stroke-emerald-500"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - clamped / 100)}
        />
      </svg>
      <span className="relative text-[10px] font-bold text-slate-700">
        {clamped}
      </span>
    </span>
  );
}

export function CustomSkillNode({ data, selected }: NodeProps<VqFlowNode>) {
  const { node, spawned } = data;
  const learner = node.learner;
  const status = learner?.status ?? "LOCKED";
  const isBoss = node.node_type === "BOSS";
  const isSideQuest = node.node_type === "SIDE_QUEST";
  const calm =
    typeof document !== "undefined" &&
    document.documentElement.dataset.calmMode === "on";

  const ring = [
    "border-2",
    status === "LOCKED" && "border-slate-300 opacity-70",
    status === "UNLOCKED" && "border-indigo-500",
    status === "STRUGGLING" && "border-rose-500",
    status === "MASTERED" && "border-emerald-500",
    status === "DECAYING" && "border-amber-500",
    isSideQuest && "border-dashed border-amber-500",
    isBoss && "border-purple-600",
    selected && "ring-4 ring-indigo-300",
  ]
    .filter(Boolean)
    .join(" ");

  const pulse =
    status === "UNLOCKED" && !calm && !isSideQuest ? "vq-node-pulse" : "";
  const glow = spawned && !calm ? "vq-node-spawn" : "";

  return (
    <div
      className={[
        "relative w-56 rounded-xl bg-white px-4 py-3 shadow-md",
        ring,
        pulse,
        glow,
      ].join(" ")}
      aria-label={`${node.title_en}, ${node.node_type}, status ${status}`}
    >
      <Handle type="target" position={Position.Top} className="!bg-slate-400" />
      <Handle type="source" position={Position.Bottom} className="!bg-slate-400" />

      <div className="mb-1 flex items-start justify-between gap-2">
        <span
          className={[
            "rounded px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide",
            isBoss
              ? "bg-purple-100 text-purple-800"
              : isSideQuest
                ? "bg-amber-100 text-amber-800"
                : "bg-indigo-50 text-indigo-700",
          ].join(" ")}
        >
          {isBoss ? "Boss" : isSideQuest ? "Side-Quest" : node.node_type}
        </span>
        {status === "LOCKED" && <Lock size={14} aria-hidden className="text-slate-400" />}
        {status === "MASTERED" && !isBoss && (
          <Shield size={14} aria-hidden className="text-emerald-600" />
        )}
        {isBoss && <Crown size={14} aria-hidden className="text-purple-600" />}
        {isSideQuest && <Sparkles size={14} aria-hidden className="text-amber-600" />}
      </div>

      {node.title_native && (
        <p className="text-sm font-semibold leading-snug text-slate-900">
          {node.title_native}
        </p>
      )}
      <p className="text-xs leading-snug text-slate-600">{node.title_en}</p>

      <div className="mt-2 flex items-center justify-between gap-2">
        {status === "STRUGGLING" && (
          <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-bold text-rose-700">
            <AlertTriangle size={10} aria-hidden />
            Side-Quest Ready
          </span>
        )}
        {status === "DECAYING" && (
          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
            Repair 60s
          </span>
        )}
        {(status === "MASTERED" || isBoss) && learner && (
          <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-slate-600">
            <HpRing hp={learner.fsrs_shield_hp} />
          </span>
        )}
        {isBoss && (
          <span className="inline-flex items-center gap-1 rounded-full bg-purple-100 px-2 py-0.5 text-[10px] font-bold text-purple-800">
            <Swords size={10} aria-hidden />
            HP {learner?.fsrs_shield_hp ?? 100}
          </span>
        )}
      </div>
    </div>
  );
}
