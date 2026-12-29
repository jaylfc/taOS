export interface OfflineModelData {
  available: boolean;
  enabled: boolean;
  running: boolean;
  healthy: boolean;
  model: string;
  licence: string;
  licence_version?: string;
  licence_accepted?: boolean;
  model_id?: string;
  sha256?: string;
  licence_note: string;
  performance_note: string;
  /** Background start job: idle, starting, downloading or failed. */
  state?: "idle" | "starting" | "downloading" | "failed";
  /** Percent downloaded, or null/absent when unknown (indeterminate). */
  progress?: number | null;
  size_bytes?: number | null;
  start_error?: { message: string; details: string } | null;
}

/** How often the panel re-reads status while a start is running. */
export const POLL_MS = 1500;

export const PLAIN_ERROR =
  "taOS could not finish setting up the model. Try again, or open Settings > Software update to repair.";

export interface PanelError {
  message: string;
  details?: string;
  /** The status itself could not be read, so it can be tried again. */
  unread?: boolean;
}

export function formatSize(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return "";
  const gb = bytes / 1e9;
  return gb >= 1 ? `${gb.toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;
}

export function isPending(state?: string): boolean {
  return state === "starting" || state === "downloading";
}
