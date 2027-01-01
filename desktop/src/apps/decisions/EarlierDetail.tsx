import { scopeLabel as projectScopeLabel } from "@/apps/ProjectsApp/invite/presets";
import { relativeTime } from "./format";

export type EarlierItem = {
  kind: "decision" | "pairing" | "scope_request" | "auth_request";
  id: string;
  who_asked: string;
  summary: string;
  outcome: "allowed" | "refused" | "expired" | "withdrawn" | "answered";
  granted: string | string[] | null;
  decided_at: number;
  decided_by?: string;
  status?: string;
  project_id?: string | null;
  requested_scopes?: string[];
  // Decision fields carried on decision/pairing rows so DecisionDetail renders them directly.
  from_agent?: string;
  from_name?: string;
  question?: string;
  answer?: unknown;
  options?: unknown[];
  context?: string;
  type?: string;
  priority?: string;
  created_at?: number;
  answered_at?: number;
};

const EXTRA_SCOPE_LABELS: Record<string, string> = {
  a2a_send: "Send messages",
  a2a_receive: "Receive messages",
  chat_session: "Chat session",
  memory_read: "Read memory",
  memory_write: "Write memory",
  decisions_read: "Read decisions",
  decisions_write: "Ask you for decisions",
  notifications_write: "Send notifications",
  cluster_read: "View cluster",
  secrets_read_own: "Read own secrets",
  registry_feeds_read: "Read registry feeds",
  observatory_control: "Observatory control",
  gpu_render: "GPU rendering",
};

export function plainScopeLabel(scope: string): string {
  const fromProject = projectScopeLabel(scope);
  if (fromProject !== scope) return fromProject;
  return EXTRA_SCOPE_LABELS[scope] ?? scope.replace(/_/g, " ");
}

export function EarlierDetail({ item }: { item: EarlierItem }) {
  const requested = (item.requested_scopes ?? []).map(plainScopeLabel);
  const granted = Array.isArray(item.granted)
    ? item.granted.map(plainScopeLabel)
    : item.granted
      ? [item.granted]
      : [];
  const when = item.decided_at
    ? relativeTime(new Date(item.decided_at * 1000).toISOString())
    : "";

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-4 rounded-2xl border border-shell-border bg-shell-surface p-5">
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="m-0 text-xs text-shell-text/60">Who asked</p>
          <h2 className="m-0 text-base font-semibold text-shell-text">{item.who_asked}</h2>
        </div>
        <span className="rounded-full bg-shell-surface-active px-2.5 py-0.5 text-xs font-medium capitalize text-shell-text">
          {item.outcome}
        </span>
      </div>
      <div className="flex flex-col gap-3 border-y border-shell-border/60 py-3">
        <div>
          <p className="m-0 text-xs text-shell-text/60">What for</p>
          <p className="m-0 mt-0.5 text-sm text-shell-text/90">{item.summary}</p>
          {requested.length > 0 && (
            <p className="m-0 mt-1 text-xs text-shell-text/70">Requested: {requested.join(", ")}</p>
          )}
        </div>
        <div>
          <p className="m-0 text-xs text-shell-text/60">What was given</p>
          <p className="m-0 mt-0.5 text-sm text-shell-text/90">
            {granted.length > 0
              ? granted.join(", ")
              : item.outcome === "refused"
                ? "Nothing (refused)"
                : "None"}
          </p>
        </div>
      </div>
      <p className="m-0 text-xs text-shell-text/60">Decided {when}</p>
    </div>
  );
}
