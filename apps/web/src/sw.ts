/// <reference lib="webworker" />
/**
 * VidyaQuest service worker (spec §11.5 Offline PWA) — Serwist injectManifest.
 *
 * - Precaches the Next build manifest (app shell).
 * - Cache-first for voice audio (SHA-256 content-addressed → immutable).
 * - Network-first with cache fallback for read-only API GETs (graph, logs,
 *   metrics) and page navigations, so the skill tree renders with no network.
 * - POSTs (quest stream, submit) are NEVER cached — telemetry queues in
 *   Dexie (`pendingTelemetry`) and syncs via /telemetry/sync-batch.
 */
import { precacheAndRoute, registerRoute } from "serwist/legacy";
import { CacheFirst, NetworkFirst } from "serwist";

// Serwist's injectManifest replaces the literal `self.__SW_MANIFEST` token
// with the build's precache manifest (injectionPoint default).
precacheAndRoute(
  // @ts-expect-error — token injected by @serwist/webpack-plugin
  self.__SW_MANIFEST as Parameters<typeof precacheAndRoute>[0],
);

// Voice files: content-addressed by SHA-256 → safe to cache forever.
registerRoute(
  ({ url }: { url: URL }) => url.pathname.startsWith("/api/v1/audio/"),
  new CacheFirst({ cacheName: "vq-audio" }),
);

// Read-only API GETs: prefer network, fall back to the cached copy offline.
registerRoute(
  ({ url, request }: { url: URL; request: Request }) =>
    request.method === "GET" && url.pathname.startsWith("/api/v1/"),
  new NetworkFirst({ cacheName: "vq-api", networkTimeoutSeconds: 4 }),
);

// Offline navigation falls back to the cached page shell.
registerRoute(
  ({ request }: { request: Request }) => request.mode === "navigate",
  new NetworkFirst({ cacheName: "vq-pages", networkTimeoutSeconds: 3 }),
);

export {};
