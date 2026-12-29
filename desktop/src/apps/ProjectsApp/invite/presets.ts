export const SCOPE_PRESETS: { value: string; label: string; defaultOn: boolean; disabled?: boolean; hint?: string }[] = [
  { value: "project_tasks", label: "See and work on tasks", defaultOn: true, disabled: true, hint: "required for project invites" },
  { value: "project_tasks_create", label: "Add new tasks", defaultOn: false, hint: "author NEW cards. project_tasks alone is read, lifecycle and comments only" },
  { value: "canvas_read", label: "See the canvas", defaultOn: true },
  { value: "canvas_write", label: "Draw on the canvas", defaultOn: true },
  { value: "files_read", label: "Read files", defaultOn: true, hint: "read the project's Files" },
  { value: "files_write", label: "Add and change files", defaultOn: false, hint: "add or edit files in the project's Files" },
];

export const scopeLabel = (scope: string) => SCOPE_PRESETS.find((s) => s.value === scope)?.label ?? scope;

export const INTERVAL_PRESETS: { label: string; secs: number }[] = [
  { label: "5m", secs: 300 },
  { label: "15m", secs: 900 },
  { label: "30m", secs: 1800 },
  { label: "1h", secs: 3600 },
  { label: "6h", secs: 21600 },
];

export interface MintResult {
  invite_id: string;
  pin: string;
  expires_ts: number;
  scopes: string[];
  approval_mode: "auto" | "manual";
  check_interval_secs: number;
  invite_url?: string | null;
}

export type AgentKind = "agent" | "cloud_agent";

export const CLOUD_AGENT_NOTE =
  "This agent runs on another company's computers. Everything it may read here leaves your home.";
export const NOT_REACHABLE = "this taOS is not reachable from the internet";

// The server's refusal for a cloud agent comes back as {"error": "..."}; show
// that sentence alone. Anything else keeps the status and the raw answer.
export function mintErrorMessage(status: number, text: string): string {
  try {
    const parsed = JSON.parse(text) as { error?: unknown };
    if (typeof parsed.error === "string" && parsed.error.startsWith(NOT_REACHABLE)) {
      return parsed.error;
    }
  } catch {
    // not JSON
  }
  return `${status}: ${text}`;
}

export function inviteUrl(inviteId: string): string {
  return `${window.location.origin}/i/${inviteId}`;
}
