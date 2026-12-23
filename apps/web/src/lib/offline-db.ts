/**
 * Dexie IndexedDB layer (spec §11.5) — offline campaign pack, cached quests,
 * audio blobs, and the `pendingTelemetry` queue that auto-syncs when the
 * browser comes back online.
 */
"use client";

import Dexie, { type Table } from "dexie";
import type { CitationSource, QuestPayload } from "./api";

export interface CachedCampaign {
  id: string;
  campaign: unknown;
  nodes: unknown[];
  edges: unknown[];
  savedAt: number;
}

export interface CachedQuest {
  nodeId: string;
  quest: QuestPayload;
  sources: CitationSource[];
  cragVerdict: string | null;
  savedAt: number;
}

export interface CachedAudio {
  textHash: string; // djb2 of the spoken text → playable offline
  url: string;
  blob: Blob;
  savedAt: number;
}

export interface PendingTelemetry {
  autoId?: number;
  questId: string;
  body: Record<string, unknown>;
  queuedAt: number;
}

class VidyaQuestDB extends Dexie {
  campaigns!: Table<CachedCampaign, string>;
  quests!: Table<CachedQuest, string>;
  audio!: Table<CachedAudio, string>;
  pendingTelemetry!: Table<PendingTelemetry, number>;

  constructor() {
    super("vidyaquest");
    this.version(1).stores({
      campaigns: "id",
      quests: "nodeId",
      audio: "textHash",
      pendingTelemetry: "++autoId, queuedAt",
    });
  }
}

export const db = new VidyaQuestDB();

/** Cheap deterministic text key for offline audio lookup (djb2). */
export function textHash(text: string): string {
  let h = 5381;
  for (let i = 0; i < text.length; i += 1) {
    h = ((h << 5) + h + text.charCodeAt(i)) >>> 0;
  }
  return h.toString(16);
}

export async function queueTelemetry(
  questId: string,
  body: Record<string, unknown>,
): Promise<void> {
  await db.pendingTelemetry.add({ questId, body, queuedAt: Date.now() });
}

export interface SyncResult {
  synced: number;
  failed: number;
}

/** Flush the offline queue through the server's replay endpoint (§11.5). */
export async function flushPendingTelemetry(): Promise<SyncResult | null> {
  const pending = await db.pendingTelemetry.toArray();
  if (pending.length === 0) return null;
  const res = await fetch("/api/v1/telemetry/sync-batch", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      events: pending.map((p) => ({ quest_id: p.questId, body: p.body })),
    }),
  });
  if (!res.ok) throw new Error(`sync failed: ${res.status}`);
  const data = (await res.json()) as SyncResult;
  await db.pendingTelemetry.clear();
  return data;
}
