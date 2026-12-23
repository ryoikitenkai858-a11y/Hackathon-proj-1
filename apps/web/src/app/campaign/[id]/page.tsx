/**
 * RPG Skill Tree Workspace (spec §11.2.2) — top HUD + React Flow DAG +
 * collapsible AI Adaptation Log drawer. Side-quests inserted live by the
 * submit API glow into the tree with their spawn animation.
 */
"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { RefreshCw, Timer, Wifi } from "lucide-react";
import { getGraph, type GraphResponse, type SkillNode } from "@/lib/api";
import { OfflineDownloadButton } from "@/components/OfflineDownloadButton";
import {
  SkillTreeCanvas,
  SkillTreeKeyboardHint,
} from "@/components/SkillTreeCanvas";
import { AdaptationLogDrawer } from "@/components/AdaptationLogDrawer";

export default function CampaignPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const campaignId = params.id;
  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setGraph(await getGraph(campaignId));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "failed to load campaign");
    }
  }, [campaignId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Light polling so a side-quest spawned in another tab appears live.
  useEffect(() => {
    const id = window.setInterval(() => {
      void refresh();
    }, 8000);
    function onAdapt() {
      void refresh();
    }
    window.addEventListener("vq:adaptation", onAdapt);
    return () => {
      window.clearInterval(id);
      window.removeEventListener("vq:adaptation", onAdapt);
    };
  }, [refresh]);

  const [simToast, setSimToast] = useState<string | null>(null);
  const [simming, setSimming] = useState(false);

  async function fastForward() {
    if (simming) return;
    setSimming(true);
    try {
      const res = await fetch("/api/v1/demo/fast-forward-days", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ days: 5, campaign_id: campaignId }),
      });
      if (!res.ok) throw new Error(`sim ${res.status}`);
      const data = (await res.json()) as {
        message: string;
        updated: Array<{ node_id: string; hp_before: number; hp_after: number }>;
      };
      setSimToast(
        data.updated.length > 0
          ? `${data.message} Shield HP: ${data.updated
              .map((u) => `${u.hp_before}→${u.hp_after}`)
              .join(", ")}`
          : "No reviewed cards to decay yet — answer a quest first.",
      );
      window.setTimeout(() => setSimToast(null), 6000);
      await refresh();
    } catch {
      setSimToast("Fast-forward failed — try again");
      window.setTimeout(() => setSimToast(null), 4000);
    } finally {
      setSimming(false);
    }
  }

  function selectNode(node: SkillNode) {
    if (node.node_type === "BOSS") {
      router.push(`/campaign/${campaignId}/boss/${node.id}`);
    } else {
      router.push(`/campaign/${campaignId}/quest/${node.id}`);
    }
  }

  if (error) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6" role="alert">
        <p className="font-semibold text-rose-900">{error}</p>
        <button
          type="button"
          onClick={() => void refresh()}
          className="mt-3 rounded-full bg-rose-600 px-4 py-2 text-sm font-bold text-white"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!graph) {
    return (
      <p className="text-slate-600" aria-live="polite">
        Loading skill tree…
      </p>
    );
  }

  const nodes = graph.nodes;
  const mastered = nodes.filter((n) => n.learner?.status === "MASTERED").length;
  const struggling = nodes.filter(
    (n) => n.learner?.status === "STRUGGLING",
  ).length;
  const sideQuests = nodes.filter((n) => n.node_type === "SIDE_QUEST").length;
  const progress = nodes.length > 0 ? Math.round((mastered / nodes.length) * 100) : 0;

  return (
    <div className="vq-fullwidth flex flex-col gap-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-indigo-600">
            Skill Tree Workspace
          </p>
          <h1 className="text-2xl font-bold leading-tight">
            {graph.campaign.title ?? graph.campaign.goal_text.slice(0, 80)}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs font-semibold">
          <span className="rounded-full bg-indigo-50 px-3 py-1.5 text-indigo-800">
            Progress {progress}% ({mastered}/{nodes.length} mastered)
          </span>
          {struggling > 0 && (
            <span className="rounded-full bg-rose-50 px-3 py-1.5 text-rose-700">
              {struggling} struggling
            </span>
          )}
          {sideQuests > 0 && (
            <span className="rounded-full bg-amber-50 px-3 py-1.5 text-amber-800">
              {sideQuests} side-quest{sideQuests > 1 ? "s" : ""}
            </span>
          )}
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-3 py-1.5 text-emerald-700">
            <Wifi size={12} aria-hidden /> Online
          </span>
          <button
            type="button"
            onClick={() => void fastForward()}
            disabled={simming}
            aria-label="Simulate 5 days of FSRS decay"
            className="inline-flex items-center gap-1 rounded-full border border-violet-300 bg-violet-50 px-3 py-1.5 text-xs font-bold text-violet-800 hover:bg-violet-100 disabled:opacity-60"
          >
            <Timer size={12} aria-hidden />
            {simming ? "Simulating…" : "+5 Days Sim"}
          </button>
          <OfflineDownloadButton campaignId={campaignId} />
          <button
            type="button"
            onClick={() => void refresh()}
            aria-label="Refresh skill tree"
            className="rounded-full border border-slate-300 p-2 text-slate-600 hover:border-indigo-400"
          >
            <RefreshCw size={13} aria-hidden />
          </button>
        </div>
      </header>

      <SkillTreeCanvas
        nodes={nodes}
        edges={graph.edges}
        onSelect={selectNode}
      />
      <SkillTreeKeyboardHint />

      <AdaptationLogDrawer campaignId={campaignId} />

      {simToast && (
        <div
          role="status"
          className="vq-toast fixed left-1/2 top-20 z-50 -translate-x-1/2 rounded-full bg-violet-500 px-5 py-3 text-sm font-bold text-white shadow-xl"
        >
          {simToast}
        </div>
      )}
    </div>
  );
}
