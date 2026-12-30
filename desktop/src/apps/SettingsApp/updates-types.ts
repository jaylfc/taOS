export interface BuildInfo {
  commit: string;
  date: string | null;
  changes: number | null;
}

export interface UpdateInfo {
  has_updates: boolean;
  current_version: string;
  new_version?: string | null;
  current_commit: string;
  new_commit?: string | null;
  current_build?: BuildInfo | null;
  new_build?: BuildInfo | null;
  fetch_error?: string | null;
}

export interface AutoUpdatePrefs {
  check_enabled?: boolean;
  update_ping_enabled?: boolean;
  last_notified_commit?: string;
  last_reminder_at?: string;
  [key: string]: unknown;
}

export interface UpdateStatus {
  current_sha: string;
  pending_restart_sha: string | null;
  auto_check: boolean;
}

export interface BranchInfo {
  branches: string[];
  current: string;
}

export interface OptionalAppCatalogEntry {
  id: string;
  version: string;
  trust: string;
  source: "core" | string;
  installed: boolean;
  update_available: boolean;
}

// Release-channel to branch mapping. The label is shown in the UI; the
// branch is sent to the API and stored as the tracked_branch preference.
export const CHANNEL_OPTIONS = [
  { label: "Stable", branch: "master", description: "Recommended for most users." },
  { label: "Beta", branch: "dev", description: "Preview upcoming features." },
] as const;
