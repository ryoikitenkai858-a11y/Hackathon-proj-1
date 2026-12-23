/**
 * PWA bootstrap (spec §11.5) — registers the Serwist service worker and
 * auto-syncs `pendingTelemetry` when the browser reconnects (Airplane Mode
 * → Online). Mounted once from the root layout.
 */
"use client";

import { useEffect, useState } from "react";
import { CloudUpload, WifiOff } from "lucide-react";
import { flushPendingTelemetry } from "@/lib/offline-db";

export function PwaBootstrap() {
  const [online, setOnline] = useState(true);
  const [syncToast, setSyncToast] = useState<string | null>(null);

  useEffect(() => {
    setOnline(navigator.onLine);

    if ("serviceWorker" in navigator && process.env.NODE_ENV === "production") {
      navigator.serviceWorker.register("/sw.js").catch(() => {
        /* SW registration is best-effort — app works without it */
      });
    }

    async function flush() {
      try {
        const res = await flushPendingTelemetry();
        if (res && res.synced > 0) {
          setSyncToast(`Synced ${res.synced} offline event(s) ✓`);
          window.dispatchEvent(new CustomEvent("vq:adaptation"));
          window.setTimeout(() => setSyncToast(null), 4000);
        }
      } catch {
        setSyncToast("Sync failed — will retry on next reconnect");
        window.setTimeout(() => setSyncToast(null), 4000);
      }
    }

    function onOnline() {
      setOnline(true);
      void flush();
    }
    function onOffline() {
      setOnline(false);
    }
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, []);

  return (
    <>
      {!online && (
        <div
          role="status"
          className="fixed bottom-3 left-3 z-50 flex items-center gap-2 rounded-full bg-slate-800 px-4 py-2 text-xs font-bold text-white shadow-lg"
        >
          <WifiOff size={14} aria-hidden />
          Offline — cached quests still work
        </div>
      )}
      {syncToast && (
        <div
          role="status"
          className="vq-toast fixed bottom-3 left-1/2 z-50 flex -translate-x-1/2 items-center gap-2 rounded-full bg-emerald-600 px-5 py-2.5 text-sm font-bold text-white shadow-xl"
        >
          <CloudUpload size={15} aria-hidden />
          {syncToast}
        </div>
      )}
    </>
  );
}
