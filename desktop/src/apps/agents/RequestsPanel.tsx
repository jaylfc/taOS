import { useState, useEffect, useCallback, useRef } from "react";
import { RefreshCw, AlertCircle, Clock } from "lucide-react";
import { capital } from "./agent-state";
import { Button } from "@/components/ui";
import { ConsentActions } from "@/components/ConsentActions";

/* ------------------------------------------------------------------ */
/*  Types                                                              */
/* ------------------------------------------------------------------ */

export interface ScopeRequestRow {
  id: string;
  canonical_id: string;
  requested_scopes: string[];
  project_id: string | null;
  reason: string;
  status: string;
  created_ts: string;
  agent_display_name: string;
}

/* ------------------------------------------------------------------ */
/*  RequestsPanel                                                      */
/* ------------------------------------------------------------------ */

const FILTER_OPTIONS = [
  { value: "pending", label: "Pending" },
  { value: "all", label: "All" },
] as const;

type Filter = (typeof FILTER_OPTIONS)[number]["value"];

export function RequestsPanel() {
  const [requests, setRequests] = useState<ScopeRequestRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("pending");
  const loadSeq = useRef(0);

  const load = useCallback(async () => {
    const seq = ++loadSeq.current;
    setErr(null);
    setLoading(true);
    try {
      const res = await fetch(
        `/api/agents/scope-requests?status=${encodeURIComponent(filter)}`,
        { credentials: "include" },
      );
      if (seq !== loadSeq.current) return;
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(
          (data as { detail?: string }).detail ?? `Failed to load requests (${res.status})`
        );
      }
      const data = (await res.json()) as { requests?: ScopeRequestRow[] };
      if (seq !== loadSeq.current) return;
      setRequests(Array.isArray(data.requests) ? data.requests : []);
      const pending = (Array.isArray(data.requests) ? data.requests : []).filter(
        (r) => r.status === "pending",
      ).length;
      window.dispatchEvent(
        new CustomEvent("taos:scope-requests-count", { detail: { count: pending } }),
      );
    } catch (e: unknown) {
      if (seq !== loadSeq.current) return;
      setErr(e instanceof Error ? e.message : "Network error");
    } finally {
      if (seq === loadSeq.current) setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    load();
    const refresh = () => {
      if (!document.hidden) void load();
    };
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [load]);

  const pendingCount = requests.filter((r) => r.status === "pending").length;

  return (
    <section aria-label="Scope requests" className="flex flex-col h-full min-h-0">
      {/* Header with filter tabs */}
      <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-shell-border select-none">
        <div className="flex items-center gap-3" role="tablist" aria-label="Request filters">
          {FILTER_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              role="tab"
              aria-selected={filter === opt.value}
              onClick={() => setFilter(opt.value)}
              className={`text-xs font-medium px-2.5 py-1 rounded-md transition-colors ${
                filter === opt.value
                  ? "bg-shell-surface-active text-shell-text"
                  : "text-shell-text-secondary hover:text-shell-text hover:bg-shell-surface-active"
              }`}
            >
              {opt.label}
              {opt.value === "pending" && pendingCount > 0 && (
                <span className="ml-1.5 inline-flex items-center justify-center rounded-full bg-[var(--color-shell-hue-orange)]/20 text-[var(--color-shell-hue-orange)] text-xs px-1.5 py-0.5 min-w-[18px]">
                  {pendingCount}
                </span>
              )}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={load}
          disabled={loading}
          className="text-shell-text-secondary hover:text-shell-text disabled:opacity-50"
          aria-label="Refresh requests"
        >
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
        </button>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto">
        {err ? (
          <div className="p-4">
            <div
              className="flex items-start gap-3 rounded-lg border border-shell-danger/30 bg-shell-danger/10 p-4"
              role="alert"
            >
              <AlertCircle size={18} className="text-[var(--color-shell-hue-red)] shrink-0 mt-0.5" />
              <div className="flex-1 min-w-0">
                <p className="text-sm text-[var(--color-shell-hue-red)] font-medium">Failed to load requests</p>
                <p className="text-xs text-[var(--color-shell-hue-red)] mt-1">{err}</p>
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={load}
                className="border-shell-danger/30 hover:bg-shell-danger/10 shrink-0"
              >
                Retry
              </Button>
            </div>
          </div>
        ) : loading ? (
          <div className="p-4 space-y-3" aria-busy="true" aria-label="Loading requests">
            {[0, 1, 2].map((i) => (
              <div
                key={i}
                className="h-16 rounded-lg border border-shell-border bg-shell-surface taos-shimmer"
              />
            ))}
          </div>
        ) : requests.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-12 px-4">
            <div className="w-12 h-12 rounded-lg flex items-center justify-center bg-shell-surface border border-shell-border mb-3">
              <Clock size={20} className="text-shell-text-tertiary" />
            </div>
            <p className="text-sm font-medium text-shell-text">
              {filter === "all" ? "No requests" : "No pending requests"}
            </p>
            <p className="text-xs text-shell-text-secondary mt-1">
              {filter === "all"
                ? "No scope requests have been submitted yet."
                : "All caught up — new requests will appear here automatically."}
            </p>
          </div>
        ) : (
          <>
            <ul className="divide-y divide-shell-border" role="list" aria-label="Scope request list">
            {requests.map((req) => {
              const isPending = req.status === "pending";
              const age = relativeTime(req.created_ts);
              return (
                <li
                  key={req.id}
                  className="px-4 py-3 hover:bg-shell-surface transition-colors"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-sm font-medium text-shell-text truncate">
                          {req.agent_display_name || req.canonical_id}
                        </span>
                        <span
                          className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${
                            isPending
                              ? "bg-[var(--color-shell-hue-orange)]/20 text-[var(--color-shell-hue-orange)]"
                              : req.status === "accepted"
                                ? "bg-[var(--color-shell-hue-green)]/20 text-[var(--color-shell-hue-green)]"
                                : "bg-shell-danger/20 text-[var(--color-shell-hue-red)]"
                          }`}
                        >
                          {capital(req.status)}
                        </span>
                      </div>
                      {req.reason && (
                        <p className="text-xs text-shell-text-secondary mt-0.5 line-clamp-1">
                          {req.reason}
                        </p>
                      )}
                      {/* A pending row's scopes and project are shown by
                          ConsentActions below (Requested vs Granted, project by
                          name); repeating them here would show the raw id again. */}
                      {!isPending && (
                        <div className="flex items-center gap-2 mt-1.5 flex-wrap">
                          {req.requested_scopes.map((scope) => (
                            <code
                              key={scope}
                              className="text-xs font-mono bg-shell-surface-active border border-shell-border rounded px-1.5 py-0.5 text-shell-text-secondary"
                            >
                              {scope}
                            </code>
                          ))}
                        </div>
                      )}
                      <div className="flex items-center gap-3 mt-1.5 text-xs text-shell-text-tertiary">
                        <span>Requested {age}</span>
                        {!isPending && req.project_id && (
                          <span className="truncate">Project: {req.project_id}</span>
                        )}
                        <code className="font-mono truncate">{req.id}</code>
                      </div>
                    </div>
                  </div>
                  {isPending && (
                    // The shared consent surface, not a bespoke Approve button:
                    // it renders the project picker for every scope the server's
                    // vocabulary marks project-bound, names the requested project
                    // by its human-readable name, and blocks Allow while the
                    // vocabulary is unknown. A bare approve here posted no
                    // project_id for project_tasks_update (a 400 nothing on screen
                    // could fix) or forwarded the agent's own project_id, which
                    // the operator never chose (tsk-ce2stw).
                    <ConsentActions
                      requestId={req.id}
                      canonicalId={req.canonical_id}
                      source="agent_scope_requests"
                      scopes={req.requested_scopes}
                      requestedProjectId={req.project_id ?? undefined}
                      onResolved={load}
                    />
                  )}
                </li>
              );
            })}
           </ul>
        </>
      )}
    </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function relativeTime(ts: string): string {
  const d = new Date(ts);
  if (isNaN(d.getTime())) return ts;
  const diff = Date.now() - d.getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d ago`;
  return d.toLocaleDateString();
}
