import type { DownloadState } from "./types";

/**
 * Downloads the controller is still working on, keyed by download id.
 * null when it could not be asked, which is not the same as none running.
 */
export async function loadRunningDownloads(): Promise<Record<string, DownloadState> | null> {
  try {
    const res = await fetch("/api/models/downloads", { credentials: "include", headers: { Accept: "application/json" } });
    if (!res.ok) return null;
    const data = await res.json().catch(() => null);
    if (!Array.isArray(data) && !Array.isArray(data?.downloads)) return null;
    const list: Array<Record<string, unknown>> = Array.isArray(data)
      ? data
      : data.downloads;
    const active: Record<string, DownloadState> = {};
    for (const d of list) {
      const st = String(d.status ?? "");
      if (st !== "pending" && st !== "starting" && st !== "downloading") continue;
      const dlId = String(d.download_id ?? d.id ?? "");
      const appId = d.app_id ? String(d.app_id) : undefined;
      const key = dlId || appId;
      if (!key) continue;
      active[key] = {
        downloadId: dlId,
        appId,
        name: String(d.name ?? key),
        percent: Number(d.percent ?? 0),
        status: st === "downloading" ? "downloading" : "starting",
      };
    }
    return active;
  } catch {
    return null;
  }
}
