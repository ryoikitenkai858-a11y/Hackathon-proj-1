/**
 * Typed VidyaQuest API client (spec §10/§11.2). Strict TS — no `any`.
 * All calls go through the Next rewrite `/api/*` → FastAPI, so the browser
 * never needs to know the backend host.
 */
"use client";

const BASE = "/api/v1";

/* ------------------------------- types ------------------------------- */

export interface Campaign {
  id: string;
  user_id: string;
  title: string | null;
  goal_text: string;
  doc_id: string | null;
  target_days: number;
  native_lang: string;
  status: string;
  created_at: string | null;
}

export type NodeStatus =
  | "LOCKED"
  | "UNLOCKED"
  | "STRUGGLING"
  | "MASTERED"
  | "DECAYING";

export interface LearnerNodeView {
  status: NodeStatus;
  bkt_mastery: number;
  fsrs_shield_hp: number;
  current_modality: string;
  current_code_mix_pct: number;
}

export interface SkillNode {
  id: string;
  campaign_id: string;
  slug: string;
  title_en: string;
  title_native: string | null;
  node_type: "CORE" | "BOSS" | "SIDE_QUEST" | string;
  tier_level: number;
  position_x: number | null;
  position_y: number | null;
  bloom_level: string;
  estimated_minutes: number;
  source_refs: string[];
  spawned_by_log_id: string | null;
  learner: LearnerNodeView | null;
}

export interface SkillEdge {
  id: string;
  source: string;
  target: string;
  edge_type: string;
}

export interface GraphResponse {
  campaign: Campaign;
  nodes: SkillNode[];
  edges: SkillEdge[];
}

export interface CreateCampaignResponse {
  campaign: Campaign;
  nodes: SkillNode[];
  edges: SkillEdge[];
  builder: string;
}

export interface AdaptationLog {
  id: string;
  created_at: string | null;
  diagnosis_tags: DiagnosisTag[];
  bkt_before: number | null;
  bkt_after: number | null;
  slip_before: number | null;
  slip_after: number | null;
  fsrs_next_review_hours: number | null;
  actions_taken: ActionTaken[];
}

export interface DiagnosisTag {
  tag: string;
  confidence: number;
  detail: string;
}

export interface ActionTaken {
  type: string;
  label: string;
  [key: string]: unknown;
}

/* ------------------------------- quests ------------------------------ */

export interface GlossaryTerm {
  en: string;
  native: string;
}

export interface ContentBlock {
  block_id: string;
  text: string;
  text_en: string;
  source_chunk_ids: string[];
  citations?: Citation[];
}

export interface Citation {
  source_tier?: string;
  page_number?: number;
  bbox?: number[];
  chunk_id?: string;
}

export interface ChallengeOption {
  id: string;
  label: string;
  misconception_tag: string | null;
  feedback: string;
}

export interface Challenge {
  type: string;
  prompt: string;
  canonical_en?: string;
  prompt_native?: string;
  options: ChallengeOption[];
  correct_option_id: string;
  hints: string[];
  sympy_script?: string;
}

export interface QuestPayload {
  quest_id?: string;
  title: string;
  content_blocks: ContentBlock[];
  challenge: Challenge | null;
  code_mix_ratio?: { native_pct: number; english_pct: number; lang: string };
  fallback?: boolean;
  warning?: string;
  xp_reward?: number;
}

export interface CitationSource {
  chunk_id: string | null;
  doc_id: string | null;
  page_number: number | null;
  bbox: number[] | null;
  section_path: string | null;
  score: number | null;
  text: string;
}

export interface TraceEvent {
  step: string;
  ts?: string;
  detail?: string;
}

export type StreamEvent =
  | { type: "trace"; step: string; node: string; detail: string }
  | {
      type: "quest_ready";
      status: string;
      quest: QuestPayload;
      crag_verdict: string | null;
      grounding: { passed?: boolean; score?: number } | null;
      sympy: { passed?: boolean; error?: string | null } | null;
      parity: { passed?: boolean } | null;
      sources: CitationSource[];
      generation_latency_ms: number;
    }
  | { type: "insufficient"; status: string; message: string }
  | { type: "error"; status: string; detail: string };

export interface SubmitResponse {
  feedback: string;
  xp_earned: number;
  bkt_update: {
    before: number;
    after: number;
    slip_eff: number;
    lexical_friction: number;
    mastery_state: string;
    fast_guess: boolean;
  };
  fsrs_update: {
    shield_hp: number;
    shield_state: string;
    rating: number;
    next_review_hours: number | null;
  };
  adaptation_log: {
    log_id: string;
    telemetry_summary: Record<string, number>;
    diagnoses: DiagnosisTag[];
    actions: ActionTaken[];
  };
  mutated_nodes: MutatedNode[];
  mutated_edges: MutatedEdge[];
  unlocked_node_ids: string[];
  side_effects: Record<string, unknown>;
}

export interface MutatedNode {
  type: string;
  label?: string;
  node?: SkillNode;
  [key: string]: unknown;
}

export interface MutatedEdge {
  type: string;
  edge?: SkillEdge;
  [key: string]: unknown;
}

/* -------------------------------- boss ------------------------------- */

export interface BossChecklistItem {
  id: string;
  concept: string;
  grade?: string;
  note?: string;
}

export interface BossStartResponse {
  session: {
    id: string;
    node_id: string;
    boss_hp: number;
    round_num: number;
    status: string;
    turns_played: number;
  };
  checklist: BossChecklistItem[];
  boss_hp: number;
  max_rounds: number;
}

export interface BossTurnResponse {
  transcript: string;
  stt_provider: string;
  checklist_updates: BossChecklistItem[];
  damage_dealt: number;
  boss_hp_remaining: number;
  npc_reply_text: string;
  npc_reply_audio_url: string | null;
  status: "IN_PROGRESS" | "VICTORY" | "RETRY";
  grader: string;
  round: number;
  victory?: Record<string, unknown>;
}

/* -------------------------------- voice ------------------------------ */

export interface TtsResponse {
  url: string | null;
  provider: string;
  cached: boolean;
  fallback: string | null;
  detail: string | null;
}

export interface SttResponse {
  text: string | null;
  provider: string;
  fallback: string | null;
  detail: string | null;
}

/* ------------------------------ transport ---------------------------- */

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body: unknown = await res.json();
      if (body && typeof body === "object" && "detail" in body) {
        const d = (body as { detail: unknown }).detail;
        detail = typeof d === "string" ? d : JSON.stringify(d);
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export async function createCampaign(body: {
  goal_text: string;
  native_lang?: string;
  starting_code_mix_pct?: number;
  title?: string;
}): Promise<CreateCampaignResponse> {
  return request<CreateCampaignResponse>("/campaigns", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function listCampaigns(): Promise<{ campaigns: Campaign[] }> {
  return request<{ campaigns: Campaign[] }>("/campaigns");
}

export async function getGraph(campaignId: string): Promise<GraphResponse> {
  return request<GraphResponse>(`/campaigns/${campaignId}/graph`);
}

export async function getAdaptationLogs(
  campaignId: string,
): Promise<{ logs: AdaptationLog[] }> {
  return request<{ logs: AdaptationLog[] }>(
    `/campaigns/${campaignId}/adaptation-logs`,
  );
}

/**
 * POST + SSE: the browser's EventSource only speaks GET, so we parse the
 * fetch stream manually (spec §10.2 ticker).
 */
export async function* streamQuest(
  nodeId: string,
  body: { user_query?: string; goal_text?: string },
): AsyncGenerator<StreamEvent> {
  const res = await fetch(`${BASE}/nodes/${nodeId}/quest/stream`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok || !res.body) {
    throw new ApiError(res.status, `stream failed: ${res.statusText}`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep: number;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const raw = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      let event = "";
      let data = "";
      for (const line of raw.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data = line.slice(6);
      }
      if (!event || !data) continue;
      try {
        const parsed = JSON.parse(data) as Record<string, unknown>;
        yield { type: event, ...parsed } as StreamEvent;
      } catch {
        /* skip malformed frame */
      }
    }
  }
}

export async function submitQuest(
  questId: string,
  body: {
    is_correct: boolean;
    selected_option_id?: string | null;
    misconception_tag?: string | null;
    response_time_ms: number;
    dwell_time_ms: number;
    expected_time_ms: number;
    translate_tap_count: number;
    translated_terms: string[];
    audio_replay_count: number;
    hint_level_used: number;
    modality_shown?: string;
  },
): Promise<SubmitResponse> {
  return request<SubmitResponse>(`/quests/${questId}/submit`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function bossStart(nodeId: string): Promise<BossStartResponse> {
  return request<BossStartResponse>(`/nodes/${nodeId}/boss/start`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export async function bossTurn(
  sessionId: string,
  transcript: string,
): Promise<BossTurnResponse> {
  return request<BossTurnResponse>(`/boss/${sessionId}/turn`, {
    method: "POST",
    body: JSON.stringify({ transcript }),
  });
}

export async function bossTurnAudio(
  sessionId: string,
  file: Blob,
  filename: string,
): Promise<BossTurnResponse> {
  const form = new FormData();
  form.append("file", file, filename);
  const res = await fetch(`${BASE}/boss/${sessionId}/turn`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) throw new ApiError(res.status, await res.text());
  return (await res.json()) as BossTurnResponse;
}

export async function tts(text: string, lang: string): Promise<TtsResponse> {
  return request<TtsResponse>("/voice/tts", {
    method: "POST",
    body: JSON.stringify({ text, lang }),
  });
}
