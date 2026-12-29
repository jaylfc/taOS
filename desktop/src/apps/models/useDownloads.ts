import { useCallback, useState } from "react";
import { withCsrf } from "@/lib/csrf";
import { loadRunningDownloads } from "./runningDownloads";
import type { AvailableModel, DownloadState } from "./types";

/** The downloads shown on the Models page: those started here and those found running. */
export function useDownloads(isAdmin: boolean) {
  const [downloading, setDownloading] = useState<Record<string, DownloadState>>({});

  const fetchRunningDownloads = useCallback(async () => {
    const active = await loadRunningDownloads();
    if (Object.keys(active).length > 0) {
      setDownloading((prev) => ({ ...active, ...prev }));
    }
  }, []);

  const handleDownload = useCallback(
    async (model: AvailableModel) => {
      if (!isAdmin) return;
      if (!model.variantId) {
        setDownloading((prev) => ({
          ...prev,
          [model.id]: { name: model.name, percent: 0, status: "error", error: "No downloadable variant" },
        }));
        return;
      }
      setDownloading((prev) => ({ ...prev, [model.id]: { name: model.name, percent: 0, status: "starting" } }));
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
          setDownloading((prev) => ({
            ...prev,
            [model.id]: {
              name: model.name,
              percent: 0,
              status: "error",
              error: (data.error as string) || (data.detail as string) || "Could not start download",
            },
          }));
          return;
        }
        setDownloading((prev) => ({
          ...prev,
          [model.id]: { name: model.name, percent: 0, status: "downloading", downloadId: String(data.download_id) },
        }));
      } catch {
        setDownloading((prev) => ({
          ...prev,
          [model.id]: { name: model.name, percent: 0, status: "error", error: "Could not reach backend" },
        }));
      }
    },
    [isAdmin],
  );

  return { downloading, setDownloading, fetchRunningDownloads, handleDownload };
}
