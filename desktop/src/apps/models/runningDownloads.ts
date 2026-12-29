import type { DownloadState } from "./types";

/** Downloads the controller is still working on, keyed the way the Models page keys them. */
export async function loadRunningDownloads(): Promise<Record<string, DownloadState>> {
  try {
    const res = await fetch("/api/models/downloads", { credentials: "include", headers: { Accept: "application/json" } });
    if (!res.ok) return {};
    const data = await res.json().catch(() => null);
    const list: Array<Record<string, unknown>> = Array.isArray(data)
      ? data
      : Array.isArray(data?.downloads)
        ? data.downloads
        : [];
    const active: Record<string, DownloadState> = {};
    for (const d of list) {
      const st = String(d.status ?? "");
      if (st !== "pending" && st !== "starting" && st !== "downloading") continue;
      const dlId = String(d.download_id ?? d.id ?? "");
      const key = String(d.app_id ?? d.model_id ?? dlId);
      if (!key) continue;
      active[key] = {
        downloadId: dlId,
        name: String(d.name ?? key),
        percent: Number(d.percent ?? 0),
        status: st === "downloading" ? "downloading" : "starting",
      };
    }
    return active;
  } catch {
    return {};
  }
}
