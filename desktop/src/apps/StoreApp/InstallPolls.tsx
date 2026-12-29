import { useEffect } from "react";
import type { ProgressSnap } from "./install-types";

const wait = () => new Promise((res) => setTimeout(res, 1500));

/** Asks how an install is going, only while one is running. */
export function ProgressPoll({ appId, onSnap }: { appId: string; onSnap: (id: string, snap: ProgressSnap) => void }) {
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      // an install that only asks a question is over before the first look
      await wait();
      while (!cancelled) {
        try {
          const r = await fetch(`/api/store/install-progress/by-app/${encodeURIComponent(appId)}`, { headers: { Accept: "application/json" } });
          if (r.ok) {
            const a = (await r.json())?.active;
            if (a && !cancelled) {
              onSnap(appId, { state: a.state, percent: a.percent ?? null, bytes_downloaded: a.bytes_downloaded ?? 0, bytes_total: a.bytes_total ?? 0, detail: a.detail ?? "", error: a.error ?? null });
              if (a.state === "installed" || a.state === "failed" || a.state === "cancelled") break;
            }
          }
        } catch { /* network blip */ }
        await wait();
      }
    })();
    return () => { cancelled = true; };
  }, [appId, onSnap]);
  return null;
}

/** Follows the base image download that goes on after a framework install returns. */
export function PrefetchPoll({ appId, onStatus }: { appId: string; onStatus: (id: string, status: string) => void }) {
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      while (!cancelled) {
        try {
          const r = await fetch("/api/agent-image/status", { headers: { Accept: "application/json" } });
          if (r.ok) {
            const status = String((await r.json())?.status ?? "idle");
            if (cancelled) break;
            onStatus(appId, status);
            if (status === "done" || status === "failed") break;
          }
        } catch { /* network blip */ }
        await wait();
      }
    })();
    return () => { cancelled = true; };
  }, [appId, onStatus]);
  return null;
}
