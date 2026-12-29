import { useCallback, useRef, useState } from "react";
import { withCsrf } from "@/lib/csrf";
import { loadRunningDownloads } from "./runningDownloads";
import type { AvailableModel, DownloadState } from "./types";

/** The downloads shown on the Models page: those started here and those found running. */
export function useDownloads(isAdmin: boolean) {
  const [downloading, setDownloading] = useState<Record<string, DownloadState>>({});

  const discovered = useRef(false);
  const starts = useRef(0);
  const waiting = useRef(new Set<string>());

  /** Asks what is already running, until the controller has answered once. */
  const fetchRunningDownloads = useCallback(async () => {
    if (discovered.current) return;
    const active = await loadRunningDownloads();
    if (!active) return;
    discovered.current = true;
    if (Object.keys(active).length > 0) {
      setDownloading((prev) => ({ ...active, ...prev }));
    }
  }, []);

  const handleDownload = useCallback(
    async (model: AvailableModel) => {
      // One start per model at a time: a second would share the row of the first.
      if (!isAdmin || waiting.current.has(model.id)) return;
      // The download id is not known until the controller answers.
      const pending = `pending:${model.id}`;
      const rowKey = `start-${++starts.current}`;
      const settle = (key: string, state: Omit<DownloadState, "name" | "appId" | "percent" | "rowKey">) =>
        setDownloading((prev) => {
          const next = { ...prev };
          delete next[pending];
          next[key] = { name: model.name, appId: model.id, rowKey, percent: 0, ...state };
          return next;
        });
      // A new start replaces the model's failed rows.
      setDownloading((prev) =>
        Object.fromEntries(Object.entries(prev).filter(([, d]) => d.appId !== model.id || d.status !== "error")),
      );
      if (!model.variantId) {
        settle(pending, { status: "error", error: "No downloadable variant" });
        return;
      }
      waiting.current.add(model.id);
      settle(pending, { status: "starting" });
      try {
        const res = await fetch(
          "/api/models/download",
          withCsrf({
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ app_id: model.id, variant_id: model.variantId }),
          }),
        );
        const data = await res.json().catch(() => ({}) as Record<string, unknown>);
        if (!res.ok || !data.download_id) {
          settle(pending, {
            status: "error",
            error: (data.error as string) || (data.detail as string) || "Could not start download",
          });
          return;
        }
        const downloadId = String(data.download_id);
        settle(downloadId, { status: "downloading", downloadId });
      } catch {
        settle(pending, { status: "error", error: "Could not reach backend" });
      } finally {
        waiting.current.delete(model.id);
      }
    },
    [isAdmin],
  );

  return { downloading, setDownloading, fetchRunningDownloads, handleDownload };
}
