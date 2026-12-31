import { relativeTime } from "./format";

export type EarlierItem = {
  kind: "decision" | "pairing" | "scope_request" | "auth_request";
  id: string;
  who_asked: string;
  summary: string;
  outcome: "allowed" | "refused" | "expired" | "withdrawn";
  granted: string | string[] | null;
  decided_at: number;
  decided_by?: string;
  project_id?: string | null;
  requested_scopes?: string[];
};

export function EarlierDetail({ item }: { item: EarlierItem }) {
  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-3 rounded-2xl border border-shell-border bg-shell-surface p-5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="m-0 text-base font-semibold text-shell-text">{item.who_asked}</h2>
        <span className="rounded-full bg-shell-surface-active px-2.5 py-0.5 text-xs font-medium capitalize text-shell-text">
          {item.outcome}
        </span>
      </div>
      <p className="m-0 text-sm text-shell-text/90">{item.summary}</p>
      {Array.isArray(item.granted) && item.granted.length > 0 && (
        <p className="m-0 text-xs text-shell-text/75">
          Granted: {item.granted.join(", ")}
        </p>
      )}
      <p className="m-0 text-xs text-shell-text/60">
        Decided {item.decided_at ? relativeTime(new Date(item.decided_at * 1000).toISOString()) : ""}
      </p>
    </div>
  );
}
