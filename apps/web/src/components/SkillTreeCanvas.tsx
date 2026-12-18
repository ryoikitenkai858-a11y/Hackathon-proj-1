/**
 * Interactive RPG Skill Tree (spec §11.2) — React Flow DAG with keyboard
 * arrow traversal, tier-based layout, and animated live Side-Quest
 * insertion (glow-in when a node appears after mount).
 */
"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  Controls,
  ReactFlow,
  type Edge,
  type Node,
  type NodeTypes,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  CustomSkillNode,
  type VqFlowNode,
  type VqNodeData,
} from "./CustomSkillNode";
import type { SkillEdge, SkillNode } from "@/lib/api";

const nodeTypes: NodeTypes = { vq: CustomSkillNode };

/** Backend positions when present, otherwise tiered left→right layout. */
function layout(
  nodes: SkillNode[],
  edges: SkillEdge[],
  spawnedIds: Set<string>,
): VqFlowNode[] {
  const hasPos = nodes.every(
    (n) => n.position_x != null && n.position_y != null,
  );
  const tierIndex = new Map<string, number>();
  if (!hasPos) {
    const byTier = new Map<number, SkillNode[]>();
    for (const n of nodes) {
      const list = byTier.get(n.tier_level) ?? [];
      list.push(n);
      byTier.set(n.tier_level, list);
    }
    for (const [, list] of byTier) {
      list.forEach((n, i) => tierIndex.set(n.id, i));
    }
  }
  return nodes.map((n) => {
    const data: VqNodeData = {
      node: n,
      spawned: spawnedIds.has(n.id),
    };
    const position = hasPos
      ? { x: n.position_x ?? 0, y: n.position_y ?? 0 }
      : {
          x: 60 + n.tier_level * 320,
          y: 60 + (tierIndex.get(n.id) ?? 0) * 190,
        };
    return {
      id: n.id,
      type: "vq",
      position,
      data,
      draggable: false,
      selectable: true,
    };
  });
}

function toFlowEdges(edges: SkillEdge[]): Edge[] {
  return edges.map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    animated: e.edge_type === "REMEDIAL_INJECT",
    style:
      e.edge_type === "REMEDIAL_INJECT"
        ? { stroke: "#d97706", strokeDasharray: "6 4", strokeWidth: 2.5 }
        : { stroke: "#94a3b8", strokeWidth: 2 },
    label: e.edge_type === "REMEDIAL_INJECT" ? "remedial" : undefined,
    labelStyle: { fontSize: 10, fill: "#b45309" },
  }));
}

export function SkillTreeCanvas({
  nodes,
  edges,
  onSelect,
  focusNodeId,
}: {
  nodes: SkillNode[];
  edges: SkillEdge[];
  onSelect: (node: SkillNode) => void;
  focusNodeId?: string;
}) {
  const knownRef = useRef<Set<string> | null>(null);
  const [spawned, setSpawned] = useState<Set<string>>(new Set());

  // First mount records the baseline; any later id is a live insertion.
  useEffect(() => {
    if (knownRef.current === null) {
      knownRef.current = new Set(nodes.map((n) => n.id));
      return;
    }
    const fresh = nodes.filter((n) => !knownRef.current?.has(n.id));
    if (fresh.length > 0) {
      setSpawned((prev) => {
        const next = new Set(prev);
        for (const n of fresh) next.add(n.id);
        return next;
      });
      for (const n of fresh) knownRef.current?.add(n.id);
    }
  }, [nodes]);

  const flowNodes = useMemo(
    () => layout(nodes, edges, spawned),
    [nodes, edges, spawned],
  );
  const flowEdges = useMemo(() => toFlowEdges(edges), [edges]);

  useEffect(() => {
    if (!focusNodeId) return;
    const el = document.querySelector<HTMLElement>(
      `[data-id="${focusNodeId}"]`,
    );
    el?.focus();
    el?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focusNodeId]);

  return (
    <div
      className="h-[68vh] min-h-[420px] w-full rounded-2xl border border-slate-200 bg-white"
      aria-label="Skill tree"
    >
      <ReactFlow
        nodes={flowNodes as Node[]}
        edges={flowEdges}
        nodeTypes={nodeTypes}
        onNodeClick={(_, node) => {
          const found = nodes.find((n) => n.id === node.id);
          if (found) onSelect(found);
        }}
        fitView
        fitViewOptions={{ padding: 0.2 }}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable
        nodesFocusable
        edgesFocusable={false}
        proOptions={{ hideAttribution: false }}
        minZoom={0.3}
        maxZoom={1.6}
      >
        <Background gap={22} color="#e2e8f0" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}

/** Re-exported so pages can render the keyboard hint without xyflow. */
export function SkillTreeKeyboardHint() {
  return (
    <p className="mt-2 text-xs text-slate-500">
      Keyboard: <kbd className="rounded border border-slate-300 px-1">Tab</kbd>{" "}
      to focus a node · arrow keys to traverse ·{" "}
      <kbd className="rounded border border-slate-300 px-1">Enter</kbd> to open.
    </p>
  );
}
