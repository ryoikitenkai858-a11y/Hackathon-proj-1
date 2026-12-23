/**
 * OfflineDownloadButton (spec §11.2.2 / §11.5) — downloads the campaign
 * offline-pack (graph + pre-generated quests) plus voice audio blobs into
 * Dexie IndexedDB so the whole campaign replays with no network.
 */
"use client";

import { useState } from "react";
import { Download, Loader2, CheckCircle2 } from "lucide-react";
import { db, textHash } from "@/lib/offline-db";
import type { QuestPayload } from "@/lib/api";

type State = "idle" | "working" | "done" | "error";

export function OfflineDownloadButton({ campaignId }: { campaignId: string }) {
  const [state, setState] = useState<State>("idle");
  const [detail, setDetail] = useState("");

  async function download() {
    if (state === "working") return;
    setState("working");
    setDetail("");
    try {
      const res = await fetch(`/api/v1/campaigns/${campaignId}/offline-pack`);
      if (!res.ok) throw new Error(`pack ${res.status}`);
      const pack = (await res.json()) as {
        campaign: { id: string };
        nodes: unknown[];
        edges: unknown[];
        quests: Array<{ node_id: string; payload: QuestPayload }>;
      };

      await db.campaigns.put({
        id: campaignId,
        campaign: pack.campaign,
        nodes: pack.nodes,
        edges: pack.edges,
        savedAt: Date.now(),
      });

      let audioCount = 0;
      for (const q of pack.quests) {
        const firstBlock = q.payload.content_blocks?.[0];
        const text = firstBlock?.text ?? q.payload.title;
        await db.quests.put({
          nodeId: q.node_id,
          quest: q.payload,
          sources: [],
          cragVerdict: null,
          savedAt: Date.now(),
        });
        // Best-effort voice prefetch → blob for offline playback.
        try {
          const ttsRes = await fetch("/api/v1/voice/tts", {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ text: text.slice(0, 400), lang: "ta" }),
          });
          const tts = (await ttsRes.json()) as { url: string | null };
          if (tts.url) {
            const audioRes = await fetch(tts.url);
            if (audioRes.ok) {
              const blob = await audioRes.blob();
              await db.audio.put({
                textHash: textHash(text.slice(0, 400)),
                url: tts.url,
                blob,
                savedAt: Date.now(),
              });
              audioCount += 1;
            }
          }
        } catch {
          /* audio prefetch is optional — Web Speech still works offline */
        }
      }

      setDetail(
        `${pack.nodes.length} nodes · ${pack.quests.length} quest(s) · ${audioCount} audio`,
      );
      setState("done");
    } catch (e) {
      setDetail(e instanceof Error ? e.message : "download failed");
      setState("error");
    }
  }

  return (
    <span className="inline-flex items-center gap-2">
      <button
        type="button"
        onClick={() => void download()}
        disabled={state === "working"}
        aria-label="Download campaign for offline use"
        className={[
          "inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-bold shadow-sm",
          state === "done"
            ? "bg-emerald-600 text-white"
            : "bg-slate-800 text-white hover:bg-slate-700",
          "disabled:opacity-60",
        ].join(" ")}
      >
        {state === "working" ? (
          <Loader2 size={13} aria-hidden className="animate-spin" />
        ) : state === "done" ? (
          <CheckCircle2 size={13} aria-hidden />
        ) : (
          <Download size={13} aria-hidden />
        )}
        {state === "done"
          ? "Cached"
          : state === "working"
            ? "Caching…"
            : "Cache for Offline"}
      </button>
      {detail && (
        <span className="text-[11px] text-slate-500" role="status">
          {detail}
        </span>
      )}
      {state === "error" && (
        <span className="text-[11px] font-semibold text-rose-600" role="alert">
          {detail}
        </span>
      )}
    </span>
  );
}
