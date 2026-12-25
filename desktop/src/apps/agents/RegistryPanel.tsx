import { useState, useEffect, useCallback, useRef } from "react";
import { createPortal } from "react-dom";
import {
  ChevronRight,
  ShieldCheck,
  CheckCircle,
  XCircle,
  PauseCircle,
  PlayCircle,
  ShieldOff,
  RefreshCw,
  ScrollText,
  ArrowRight,
  UserPlus,
  Archive,
  Pencil,
} from "lucide-react";
import { Button, Card, Input } from "@/components/ui";
import { projectsApi } from "@/lib/projects";
import { AssignAgentToProjectDialog } from "./AssignAgentToProjectDialog";
import { AgentGrantsPanel } from "./AgentGrantsPanel";
import { InviteAgentDialog } from "@/apps/ProjectsApp/InviteAgentDialog";
import { PendingAgentInvites } from "./PendingAgentInvites";
import { ConsentActions } from "@/components/ConsentActions";
import { copyText } from "@/lib/clipboard";

/* ------------------------------------------------------------------ */
/*  Types                                                               */
/* ------------------------------------------------------------------ */

export type RegistryStatus =
  | "pending"
  | "active"
  | "suspended"
  | "rejected"
  | "revoked";

export interface RegistryEntry {
  canonical_id: string;
  framework: string;
  display_name: string;
  user_id: string;
  origin: string;
  handle: string;
  role: string | null;
  capabilities: string[];
  status: RegistryStatus;
  registered_at: string;
  updated_at: string | null;
  revoked_at: string | null;
}

/* ------------------------------------------------------------------ */
/*  Helpers                                                             */
/* ------------------------------------------------------------------ */

/** Strip a leading "@" for display only, "@" is bus-addressing syntax, not a name. */
export function stripAt(s: string): string {
  return s.startsWith("@") ? s.slice(1) : s;
}

/** True when two registry snapshots are identical by id and content (poll no-op). */
export function registryEntriesEqual(a: RegistryEntry[], b: RegistryEntry[]): boolean {
  if (a === b) return true;
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    const x = a[i];
    const y = b[i];
    if (!x || !y) return false;
    if (
      x.canonical_id !== y.canonical_id ||
      x.framework !== y.framework ||
      x.display_name !== y.display_name ||
      x.user_id !== y.user_id ||
      x.origin !== y.origin ||
      x.handle !== y.handle ||
      x.role !== y.role ||
      x.status !== y.status ||
      x.registered_at !== y.registered_at ||
      x.updated_at !== y.updated_at ||
      x.revoked_at !== y.revoked_at
    ) {
      return false;
    }
    const xc = x.capabilities;
    const yc = y.capabilities;
    if (xc.length !== yc.length || xc.some((c, j) => c !== yc[j])) return false;
  }
  return true;
}

function relativeTime(ts: string | null): string {
  if (!ts) return "—";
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

const STATUS_STYLES: Record<RegistryStatus, string> = {
  pending: "bg-amber-500/20 text-amber-300 border-amber-500/30",
  active: "bg-emerald-500/20 text-emerald-300 border-emerald-500/30",
  suspended: "bg-orange-500/20 text-orange-300 border-orange-500/30",
  rejected: "bg-red-500/20 text-red-300 border-red-500/30",
  revoked: "bg-white/5 text-shell-text-tertiary border-white/10",
};

async function registryAction(
  canonical_id: string,
  action: "approve" | "reject" | "suspend" | "reactivate" | "revoke",
): Promise<RegistryEntry> {
  const method = action === "revoke" ? "DELETE" : "POST";
  const url =
    action === "revoke"
      ? `/api/agents/registry/${encodeURIComponent(canonical_id)}`
      : `/api/agents/registry/${encodeURIComponent(canonical_id)}/${action}`;
  const resp = await fetch(url, { method, credentials: "include" });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({}));
    throw new Error((err as { error?: string }).error ?? `HTTP ${resp.status}`);
  }
  return resp.json();
}

/* ------------------------------------------------------------------ */
/*  PendingScopeRequests                                                */
/* ------------------------------------------------------------------ */

export interface ScopeRequest {
  id: string;
  canonical_id: string;
  requested_scopes: string[];
  project_id: string | null;
  reason: string;
  status: string;
  created_ts: string;
}

/**
 * Pending scope requests for one registered agent, rendered inline in its
 * registry row.
 *
 * Approval used to depend entirely on the bell notification raised at create
 * time: the request_id lived only in that payload, so dismissing the toast
 * stranded the request -- still pending, still counting against the server's
 * pending cap, and addressable by nobody. This list reads the requests back
 * from the server instead, so the durable record is the source of truth and a
 * dismissed notification costs nothing.
 *
 * The Allow / Deny controls are the SAME ConsentActions component the
 * notification renders (source "agent_scope_requests"), so the two surfaces
 * cannot drift apart in what they send to approve.
 */
function PendingScopeRequests({
  canonicalId,
  agentLabel,
}: {
  canonicalId: string;
  agentLabel: string;
}) {
  const [requests, setRequests] = useState<ScopeRequest[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const loadSeq = useRef(0);

  const load = useCallback(async () => {
    const seq = ++loadSeq.current;
    try {
      const res = await fetch(
        `/api/agents/registry/${encodeURIComponent(canonicalId)}/scope-requests?status=pending`,
        { credentials: "include" },
      );
      if (seq !== loadSeq.current) return;
      if (!res.ok) {
        const msg =
          res.status === 404
            ? "You do not have permission to view requests for this agent."
            : `Failed to load scope requests (${res.status})`;
        setRequests([]);
        setErr(msg);
        return;
      }
      const data = (await res.json()) as { requests?: ScopeRequest[] };
      if (seq !== loadSeq.current) return;
      setRequests(Array.isArray(data.requests) ? data.requests : []);
      setErr(null);
    } catch (e: unknown) {
      if (seq !== loadSeq.current) return;
      setErr(e instanceof Error ? e.message : "Network error");
    }
  }, [canonicalId]);

  useEffect(() => {
    load();
    // Refresh on return-to-window rather than on a timer: one poll per agent
    // per tick would multiply the panel's request rate by the number of
    // registered agents, and the problem this list solves is durability (the
    // request outliving its notification), not sub-second latency.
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

  if (err) {
    return (
      <p className="text-[11px] text-red-400" role="alert">
        {err}
      </p>
    );
  }
  if (requests.length === 0) return null;

  return (
    <section
      className="mt-1 rounded-md border border-amber-500/20 bg-amber-500/[0.06] px-3 py-2"
      aria-label={`Pending scope requests for ${agentLabel}`}
    >
      <h4 className="text-[11px] font-medium uppercase tracking-wide text-amber-300">
        {requests.length === 1
          ? "1 pending scope request"
          : `${requests.length} pending scope requests`}
      </h4>
      <ul className="mt-1 flex flex-col gap-2">
        {requests.map((req) => (
          <li key={req.id}>
            {req.reason && (
              <p className="text-[11px] text-shell-text-secondary">{req.reason}</p>
            )}
            <p className="text-[10px] text-shell-text-tertiary">
              requested {relativeTime(req.created_ts)}
              {" \u00b7 "}
              <code className="font-mono">{req.id}</code>
            </p>
            <ConsentActions
              requestId={req.id}
              canonicalId={req.canonical_id}
              source="agent_scope_requests"
              scopes={req.requested_scopes}
              requestedProjectId={req.project_id ?? undefined}
              onResolved={load}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  ProjectGrantsPanel                                                  */
/*                                                                      */
/*  Per-project grant surface: shows the active grants an agent holds   */
/*  on each project (grouped by project) and offers a per-scope revoke  */
/*  button that calls POST                                             */
/*  /api/projects/{project_id}/members/revoke-agent, the same endpoint  */
/*  used by assign-agent reconcile. (taOS #2148 follow-up / #2985)      */
/* ------------------------------------------------------------------ */

interface GrantRow {
  canonical_id: string;
  scope: string;
  tier: string;
  project_id: string | null;
  granted_at: string;
  expires_at: string | null;
}

/**
 * Pull a human-readable message out of a failed response body.
 *
 * FastAPI raises ``HTTPException``, which serialises as ``{"detail": ...}``,
 * so ``detail`` is the field that carries the reason. ``detail`` is a string
 * for a raised exception and a list of objects for a validation error. Some
 * older handlers still answer with ``{"error": ...}``; that is kept as a
 * fallback so neither shape degrades to a bare status code.
 */
function responseErrorMessage(body: unknown, status: number): string {
  if (body && typeof body === "object") {
    const { detail, error } = body as { detail?: unknown; error?: unknown };
    if (typeof detail === "string" && detail) return detail;
    if (Array.isArray(detail)) {
      const msgs = detail
        .map((d) =>
          d && typeof d === "object" && typeof (d as { msg?: unknown }).msg === "string"
            ? (d as { msg: string }).msg
            : null,
        )
        .filter((m): m is string => Boolean(m));
      if (msgs.length > 0) return msgs.join("; ");
    }
    if (typeof error === "string" && error) return error;
  }
  return `HTTP ${status}`;
}

/** A grant is live while it has no expiry, or its expiry is still ahead. */
function isGrantExpired(expiresAt: string | null, now: number): boolean {
  if (!expiresAt) return false;
  const ts = Date.parse(expiresAt);
  // An unparseable timestamp is not evidence of expiry; leave it as before.
  return !Number.isNaN(ts) && ts <= now;
}

async function revokeAgentScopeFromProject(
  canonicalId: string,
  projectId: string,
  scope: string,
): Promise<void> {
  const res = await fetch(
    `/api/projects/${encodeURIComponent(projectId)}/members/revoke-agent`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify({ canonical_id: canonicalId, scopes: [scope] }),
    },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(responseErrorMessage(err, res.status));
  }
}

function ProjectGrantsPanel({
  canonicalId,
  agentLabel,
  onRevoked,
}: {
  canonicalId: string;
  agentLabel: string;
  onRevoked: () => void;
}) {
  // Admin-only surface. The data comes from GET /api/agents/registry/grants,
  // which is admin-gated (or a registry feed JWT), and the revoke button posts
  // to the owner-or-admin revoke-agent route. A non-admin project owner has no
  // readable source for these rows, so the parent renders this panel for
  // admins only rather than showing an owner a guaranteed 403.
  const [grants, setGrants] = useState<GrantRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Keyed on "<project>:<scope>": the same scope name can be held on several
  // projects, and a revoke in flight on one must not disable the others.
  const [revokingKey, setRevokingKey] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(
        `/api/agents/registry/grants?canonical_id=${encodeURIComponent(canonicalId)}`,
        { credentials: "include" },
      );
      if (!res.ok) {
        setError(`Failed to load grants (${res.status})`);
        setGrants([]);
        return;
      }
      const data = (await res.json()) as { grants?: GrantRow[] };
      setGrants(Array.isArray(data.grants) ? data.grants : []);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Network error");
    } finally {
      setLoading(false);
    }
  }, [canonicalId]);

  useEffect(() => {
    void load();
  }, [load]);

  // Group grants by project_id. The admin ?canonical_id= feed is deliberately
  // unfiltered (see list_active_grants in routes/agent_registry.py), so expired
  // rows arrive here too and must be marked rather than shown as live.
  const now = Date.now();
  const byProject = new Map<string | null, GrantRow[]>();
  for (const g of grants) {
    const key = g.project_id;
    const arr = byProject.get(key) ?? [];
    arr.push(g);
    byProject.set(key, arr);
  }

  async function handleRevoke(scope: string, projectId: string | null) {
    if (projectId === null) return; // Global grants are revoked via the registry entry revoke button.
    if (!window.confirm(`Revoke \`${scope}\` from ${agentLabel} on this project?`)) return;
    const key = `${projectId}:${scope}`;
    setRevokingKey(key);
    try {
      await revokeAgentScopeFromProject(canonicalId, projectId, scope);
      void load();
      onRevoked();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Network error");
    } finally {
      setRevokingKey(null);
    }
  }

  return (
    <section
      className="mt-2 pt-2 border-t border-white/5"
      aria-label={`Project grants for ${agentLabel}`}
    >
      <div className="flex items-center gap-2 text-[10px] text-shell-text-tertiary uppercase mb-1.5">
        <ScrollText size={10} />
        <span>Project grants</span>
      </div>
      {loading && (
        <div className="text-[11px] text-shell-text-tertiary py-1">Loading grants…</div>
      )}
      {error && (
        <div className="text-[11px] text-red-400" role="alert">{error}</div>
      )}
      {byProject.size === 0 && !loading && !error && (
        <div className="text-[11px] text-shell-text-tertiary py-1">
          No project-bound grants.
        </div>
      )}
      {[...byProject.entries()].map(([projectId, scopes]) => (
        <div
          key={projectId ?? "global"}
          className="mb-2 last:mb-0"
        >
          <div className="text-[10px] text-shell-text-tertiary mb-1">
            {projectId ? `Project: ${projectId}` : "Global"}
          </div>
          <div className="flex flex-wrap gap-1">
            {scopes.map((g) => {
              const expired = isGrantExpired(g.expires_at, now);
              const rowTitle = g.expires_at
                ? `Granted ${g.granted_at} \u00b7 expires ${g.expires_at}`
                : `Granted ${g.granted_at}`;
              return (
                <span
                  key={`${projectId ?? "global"}:${g.scope}`}
                  className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] bg-white/5 border border-white/10"
                  title={rowTitle}
                >
                  <code className="font-mono">{g.scope}</code>
                  {expired && (
                    <span
                      className="px-1 rounded-sm text-[9px] uppercase tracking-wide bg-amber-500/10 border border-amber-500/30 text-amber-300"
                      title={`This grant expired at ${g.expires_at} and has no effect`}
                    >
                      expired
                    </span>
                  )}
                  {projectId && !expired && (
                    <button
                      type="button"
                      onClick={() => handleRevoke(g.scope, projectId)}
                      disabled={revokingKey === `${projectId}:${g.scope}`}
                      className="hover:text-red-400 disabled:opacity-50"
                      aria-label={`Revoke ${g.scope} from ${agentLabel}`}
                      title="Revoke this scope"
                    >
                      <XCircle size={10} />
                    </button>
                  )}
                </span>
              );
            })}
          </div>
        </div>
      ))}
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  RegistryEntryRow                                                    */
/* ------------------------------------------------------------------ */

function RegistryEntryRow({
  entry,
  isAdmin,
  currentUserId,
  onAction,
  onAssign,
  onGrants,
  onPatchHandle,
  onRevoke,
}: {
  entry: RegistryEntry;
  isAdmin: boolean;
  currentUserId: string;
  onAction: (id: string, action: "approve" | "reject" | "suspend" | "reactivate" | "revoke") => Promise<void>;
  onAssign: (entry: RegistryEntry) => void;
  onGrants: (entry: RegistryEntry) => void;
  onPatchHandle: (id: string, handle: string) => Promise<void>;
  onRevoke: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editingHandle, setEditingHandle] = useState(false);
  const [handleDraft, setHandleDraft] = useState(stripAt(entry.handle));
  const [savingHandle, setSavingHandle] = useState(false);
  const [handleErr, setHandleErr] = useState<string | null>(null);
  const isOwner = entry.user_id === currentUserId;
  const canEditHandle = isAdmin || isOwner;
  const canRevoke = (isAdmin || isOwner) && (entry.status === "active" || entry.status === "suspended");
  const canAssign = (isAdmin || isOwner) && entry.status === "active";

  useEffect(() => {
    setHandleDraft(stripAt(entry.handle));
  }, [entry.handle]);

  async function saveHandle() {
    const trimmed = stripAt(handleDraft.trim());
    if (trimmed === stripAt(entry.handle)) {
      setEditingHandle(false);
      setHandleErr(null);
      return;
    }
    setSavingHandle(true);
    setHandleErr(null);
    try {
      await onPatchHandle(entry.canonical_id, trimmed);
      setEditingHandle(false);
    } catch (e: unknown) {
      setHandleErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSavingHandle(false);
    }
  }

  async function act(action: "approve" | "reject" | "suspend" | "reactivate" | "revoke") {
    setBusy(true);
    setErr(null);
    try {
      await onAction(entry.canonical_id, action);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="flex flex-col gap-2 px-4 py-3">
      <div className="flex items-center gap-3 flex-wrap">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-medium text-sm truncate">
              {stripAt(entry.display_name || entry.handle || entry.framework)}
            </span>
            <span
              className={`inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium border ${STATUS_STYLES[entry.status] ?? STATUS_STYLES.revoked}`}
              aria-label={`Status: ${entry.status}`}
            >
              {entry.status}
            </span>
            <span className="text-[11px] text-shell-text-tertiary">{entry.framework}</span>
          </div>
          <div className="flex items-center gap-3 mt-0.5 flex-wrap">
            <code
              className="text-[10px] text-shell-text-tertiary font-mono truncate max-w-[220px]"
              title={entry.canonical_id}
            >
              {entry.canonical_id}
            </code>
            <span className="text-[11px] text-shell-text-tertiary">
              registered {relativeTime(entry.registered_at)}
            </span>
            {isAdmin && (
              <span className="text-[11px] text-shell-text-tertiary">
                by {entry.user_id}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 mt-1">
            <span className="text-[11px] text-shell-text-tertiary">
              {entry.handle ? `@${stripAt(entry.handle)}` : "no handle"}
            </span>
            {canEditHandle && (
              editingHandle ? (
                <>
                  <Input
                    value={handleDraft}
                    aria-label="Agent handle"
                    onChange={(e) => setHandleDraft(e.target.value)}
                    className="h-7 text-xs w-40"
                    autoFocus
                    onKeyDown={(e) => {
                      if (e.key === "Enter") saveHandle();
                      if (e.key === "Escape") {
                        setHandleDraft(stripAt(entry.handle));
                        setEditingHandle(false);
                        setHandleErr(null);
                      }
                    }}
                    disabled={savingHandle}
                  />
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7 hover:bg-emerald-500/15 hover:text-emerald-400"
                    onClick={saveHandle}
                    disabled={savingHandle}
                    title="Save handle"
                  >
                    <CheckCircle size={14} />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7 hover:bg-zinc-500/15 hover:text-zinc-400"
                    onClick={() => {
                      setHandleDraft(stripAt(entry.handle));
                      setEditingHandle(false);
                      setHandleErr(null);
                    }}
                    disabled={savingHandle}
                    title="Cancel"
                  >
                    <XCircle size={14} />
                  </Button>
                </>
              ) : (
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7 hover:bg-white/[0.06] hover:text-shell-text"
                  onClick={() => setEditingHandle(true)}
                  title="Edit handle"
                >
                  <Pencil size={12} />
                </Button>
              )
            )}
            {handleErr && (
              <span className="text-[11px] text-red-400" role="alert">{handleErr}</span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0" role="group" aria-label="Registry actions">
          {entry.status === "pending" && isAdmin && (
            <>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7 hover:bg-emerald-500/15 hover:text-emerald-400"
                onClick={() => act("approve")}
                disabled={busy}
                aria-label={`Approve ${stripAt(entry.display_name) || entry.canonical_id}`}
                title="Approve"
              >
                <CheckCircle size={14} />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7 hover:bg-red-500/15 hover:text-red-400"
                onClick={() => act("reject")}
                disabled={busy}
                aria-label={`Reject ${stripAt(entry.display_name) || entry.canonical_id}`}
                title="Reject"
              >
                <XCircle size={14} />
              </Button>
            </>
          )}
          {entry.status === "active" && isAdmin && (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-orange-500/15 hover:text-orange-400"
              onClick={() => act("suspend")}
              disabled={busy}
              aria-label={`Suspend ${stripAt(entry.display_name) || entry.canonical_id}`}
              title="Suspend"
            >
              <PauseCircle size={14} />
            </Button>
          )}
          {entry.status === "suspended" && isAdmin && (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-emerald-500/15 hover:text-emerald-400"
              onClick={() => act("reactivate")}
              disabled={busy}
              aria-label={`Reactivate ${stripAt(entry.display_name) || entry.canonical_id}`}
              title="Reactivate"
            >
              <PlayCircle size={14} />
            </Button>
          )}
          {canRevoke && (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-red-500/15 hover:text-red-400"
              onClick={() => act("revoke")}
              disabled={busy}
              aria-label={`Revoke ${stripAt(entry.display_name) || entry.canonical_id}`}
              title="Revoke"
            >
              <ShieldOff size={14} />
            </Button>
          )}
          {canAssign && (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-blue-500/15 hover:text-blue-400"
              onClick={() => onAssign(entry)}
              disabled={busy}
              aria-label={`Assign ${stripAt(entry.display_name) || entry.canonical_id} to project`}
              title="Assign to project"
            >
              <UserPlus size={14} />
            </Button>
          )}
          {isAdmin && entry.status === "active" && (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-purple-500/15 hover:text-purple-400"
              onClick={() => onGrants(entry)}
              disabled={busy}
              aria-label={`Manage grants for ${stripAt(entry.display_name) || entry.canonical_id}`}
              title="Manage grants"
            >
              <ScrollText size={14} />
            </Button>
          )}
        </div>
      </div>
      {err && (
        <p className="text-[11px] text-red-400" role="alert">{err}</p>
      )}
      {entry.status === "active" && (isAdmin || isOwner) && (
        <PendingScopeRequests
          canonicalId={entry.canonical_id}
          agentLabel={stripAt(entry.display_name) || entry.canonical_id}
        />
      )}
      {entry.status === "active" && isAdmin && (
        <ProjectGrantsPanel
          canonicalId={entry.canonical_id}
          agentLabel={stripAt(entry.display_name) || entry.canonical_id}
          onRevoked={onRevoke}
        />
      )}
    </Card>
  );
}

/* ------------------------------------------------------------------ */
/*  GovernanceAuditPanel                                                */
/* ------------------------------------------------------------------ */

interface GovernanceEvent {
  id: string;
  ts: number;
  payload: {
    action: string;
    canonical_id: string;
    actor_user_id: string;
    before_status: string;
    after_status: string;
  };
}

const ACTION_LABELS: Record<string, string> = {
  approve: "approved",
  reject: "rejected",
  suspend: "suspended",
  reactivate: "reactivated",
  revoke: "revoked",
};

function GovernanceAuditPanel({ isAdmin }: { isAdmin: boolean }) {
  const [expanded, setExpanded] = useState(false);
  const [events, setEvents] = useState<GovernanceEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const resp = await fetch(
        "/api/agents/taos-governance/trace?kind=governance&limit=50",
        { credentials: "include" },
      );
      if (resp.ok) {
        const data = await resp.json();
        setEvents((data.events ?? []) as GovernanceEvent[]);
      } else if (resp.status !== 404) {
        setErr(`Failed to load audit log (${resp.status})`);
      }
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Network error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (expanded) load();
  }, [expanded, load]);

  if (!isAdmin) return null;

  return (
    <section className="mt-3" aria-label="Governance audit log">
      <button
        onClick={() => setExpanded((v) => !v)}
        className="flex items-center gap-2 text-xs text-shell-text-tertiary hover:text-shell-text-secondary transition-colors mb-2 w-full"
        aria-expanded={expanded}
        aria-controls="governance-audit-panel"
      >
        <ChevronRight
          size={13}
          className={`transition-transform shrink-0 ${expanded ? "rotate-90" : ""}`}
          aria-hidden
        />
        <ScrollText size={12} aria-hidden />
        <span>Governance audit log</span>
        {events.length > 0 && (
          <span className="text-shell-text-tertiary">({events.length})</span>
        )}
      </button>

      <div
        id="governance-audit-panel"
        className={`space-y-1.5 ${expanded ? "" : "hidden"}`}
      >
        {loading ? (
          <div className="flex items-center gap-2 text-xs text-shell-text-tertiary py-1">
            <RefreshCw size={11} className="animate-spin" aria-hidden />
            Loading…
          </div>
        ) : err ? (
          <p className="text-xs text-red-400" role="alert">{err}</p>
        ) : events.length === 0 ? (
          <p className="text-xs text-shell-text-tertiary py-1">
            No governance events recorded yet.
          </p>
        ) : (
          events.map((ev) => {
            const p = ev.payload;
            const when = new Date(ev.ts * 1000).toLocaleString();
            const label = ACTION_LABELS[p.action] ?? p.action;
            return (
              <div
                key={ev.id}
                className="flex items-start gap-2 px-3 py-2 rounded bg-white/3 border border-white/5 text-[11px]"
                role="listitem"
              >
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="font-medium">{p.actor_user_id}</span>
                    <span className="text-shell-text-tertiary">{label}</span>
                    <code
                      className="font-mono text-shell-text-secondary truncate max-w-[180px]"
                      title={p.canonical_id}
                    >
                      {p.canonical_id}
                    </code>
                  </div>
                  <div className="flex items-center gap-1 mt-0.5 text-shell-text-tertiary">
                    <span>{p.before_status}</span>
                    <ArrowRight size={10} aria-label="to" />
                    <span>{p.after_status}</span>
                    <span className="ml-2">{when}</span>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  InviteExternalAgentPicker                                           */
/* ------------------------------------------------------------------ */

/** OS-level (project-less) mint result: the redeemable URL + PIN. */
interface OsInviteResult {
  invite_id: string;
  pin: string;
}

function osInviteUrl(inviteId: string): string {
  return `${window.location.origin}/i/${inviteId}`;
}

function InviteExternalAgentPicker({
  onCancel,
  onPick,
}: {
  onCancel: () => void;
  onPick: (projectId: string) => void;
}) {
  const [projects, setProjects] = useState<import("@/lib/projects").Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [alias, setAlias] = useState("");
  // "" is the default "None" option: available in chat, assign to projects later.
  const [selected, setSelected] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<OsInviteResult | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setErr(null);
    projectsApi
      .list()
      .then((rows) => {
        if (!active) return;
        const list: import("@/lib/projects").Project[] = Array.isArray(rows) ? rows : [];
        setProjects(list);
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : "Failed to load projects");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const copy = async (text: string) => {
    await copyText(text);
  };

  const mintOsInvite = async () => {
    setSubmitting(true);
    setErr(null);
    try {
      const r = await fetch("/api/agents/invites", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scopes: ["a2a_send", "a2a_receive"],
          approval_mode: "auto",
          check_interval_secs: 1800,
          display_name: alias.trim() || null,
        }),
      });
      if (!r.ok) {
        const text = await r.text().catch(() => r.statusText);
        throw new Error(`${r.status}: ${text}`);
      }
      const data = (await r.json()) as OsInviteResult;
      setResult(data);
    } catch (e) {
      setErr(String(e));
    } finally {
      setSubmitting(false);
    }
  };

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    if (selected) {
      // A project was chosen: chain to the existing project-scoped mint UI.
      onPick(selected);
      return;
    }
    void mintOsInvite();
  };

  const instruction = result
    ? `Fetch ${osInviteUrl(result.invite_id)} and redeem with PIN ${result.pin}; follow the returned JSON instructions to join taOS as an external agent.`
    : "";

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Invite external agent"
      className="fixed inset-0 z-[10001] bg-black/50 flex items-center justify-center p-4"
    >
      {result ? (
        <section
          className="bg-zinc-900 p-4 rounded shadow w-full max-w-lg space-y-3"
          aria-label="Invite result"
        >
          <h3 className="text-lg font-semibold">Invite external agent</h3>
          <div className="space-y-1">
            <div className="text-xs text-zinc-400">Invite URL</div>
            <div className="flex items-center gap-2">
              <code className="text-sm break-all bg-zinc-800 rounded px-2 py-1 flex-1">
                {osInviteUrl(result.invite_id)}
              </code>
              <button
                type="button"
                onClick={() => copy(osInviteUrl(result.invite_id))}
                className="text-xs px-2 py-1 bg-zinc-800 rounded hover:bg-zinc-700"
                aria-label="Copy invite URL"
              >
                Copy
              </button>
            </div>
          </div>
          <div className="space-y-1">
            <div className="text-xs text-zinc-400">PIN (shown once)</div>
            <div className="flex items-center gap-2">
              <div className="text-4xl font-bold tracking-widest tabular-nums">{result.pin}</div>
              <button
                type="button"
                onClick={() => copy(result.pin)}
                className="text-xs px-2 py-1 bg-zinc-800 rounded hover:bg-zinc-700"
                aria-label="Copy PIN"
              >
                Copy
              </button>
            </div>
          </div>
          <div className="space-y-1">
            <div className="text-xs text-zinc-400">Agent instruction</div>
            <div className="flex items-start gap-2">
              <code className="text-xs break-all bg-zinc-800 rounded px-2 py-1 flex-1">{instruction}</code>
              <button
                type="button"
                onClick={() => copy(instruction)}
                className="text-xs px-2 py-1 bg-zinc-800 rounded hover:bg-zinc-700 whitespace-nowrap"
                aria-label="Copy instruction"
              >
                Copy
              </button>
            </div>
          </div>
          <p className="text-xs text-zinc-500">
            This agent has no project yet. Assign it to projects later from its
            row in the registry.
          </p>
          <button
            type="button"
            onClick={onCancel}
            className="px-3 py-1 text-sm bg-zinc-800 rounded hover:bg-zinc-700"
          >
            Done
          </button>
        </section>
      ) : (
        <form
          onSubmit={onSubmit}
          className="bg-zinc-900 p-4 rounded shadow w-full max-w-md space-y-3"
        >
          <h3 className="text-lg font-semibold">Invite external agent</h3>
          <label className="block text-sm">
            <span className="text-zinc-400">Name / alias</span>
            <input
              type="text"
              value={alias}
              onChange={(e) => setAlias(e.target.value)}
              placeholder="e.g. Scout"
              className="w-full mt-1 px-2 py-1 bg-zinc-800 rounded"
              aria-label="Agent name or alias"
            />
          </label>
          {loading ? (
            <div className="text-xs text-zinc-500">Loading projects…</div>
          ) : (
            <label className="block text-sm">
              <span className="text-zinc-400">Project</span>
              <select
                value={selected}
                onChange={(e) => setSelected(e.target.value)}
                className="w-full mt-1 px-2 py-1 bg-zinc-800 rounded"
                aria-label="Project to invite into"
              >
                <option value="">None — available in chat, assign to projects later</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name || p.slug}
                  </option>
                ))}
              </select>
            </label>
          )}
          {err && (
            <p role="alert" className="text-red-400 text-xs">{err}</p>
          )}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={onCancel}
              disabled={submitting}
              className="px-3 py-1 text-sm disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-3 py-1 bg-blue-600 rounded text-sm disabled:opacity-50"
            >
              {selected ? "Continue" : submitting ? "Creating…" : "Create invite"}
            </button>
          </div>
        </form>
      )}
    </div>,
    document.body,
  );
}

/* ------------------------------------------------------------------ */
/*  RegistryPanel                                                       */
/* ------------------------------------------------------------------ */

export function RegistryPanel() {
  const [expanded, setExpanded] = useState(false);
  const [entries, setEntries] = useState<RegistryEntry[]>([]);
  const [isAdmin, setIsAdmin] = useState(false);
  const [currentUserId, setCurrentUserId] = useState("");
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  // Invite / assign dialogs (Feature: invite + assign external agents to projects).
  const [inviteProjectId, setInviteProjectId] = useState<string | null>(null);
  const [invitePickerOpen, setInvitePickerOpen] = useState(false);
  const [assignEntry, setAssignEntry] = useState<RegistryEntry | null>(null);
  // Bumped whenever an invite dialog closes so the pending-invites section
  // refetches (a mint inside the dialog changes the aggregate).
  const [invitesNonce, setInvitesNonce] = useState(0);
  const [grantsEntry, setGrantsEntry] = useState<RegistryEntry | null>(null);
  // Monotonic counter, only the latest in-flight response is applied.
  const loadSeq = useRef(0);

  /** Load registry. quiet=true skips the loading spinner so polls do not unmount the list. */
  const load = useCallback(async ({ quiet = false }: { quiet?: boolean } = {}) => {
    const seq = ++loadSeq.current;
    if (!quiet) {
      setLoading(true);
      setErr(null);
    }
    try {
      const [statusResp, registryResp] = await Promise.all([
        fetch("/auth/status", { credentials: "include" }),
        fetch("/api/agents/registry", { credentials: "include" }),
      ]);
      if (seq !== loadSeq.current) return; // stale, a newer load fired; discard
      if (statusResp.ok) {
        const s = await statusResp.json();
        const nextAdmin = !!s.user?.is_admin;
        const nextUserId = (s.user?.id as string | undefined) ?? "";
        setIsAdmin((prev) => (prev === nextAdmin ? prev : nextAdmin));
        setCurrentUserId((prev) => (prev === nextUserId ? prev : nextUserId));
      }
      if (registryResp.ok) {
        const data = await registryResp.json();
        const next: RegistryEntry[] = Array.isArray(data) ? data : [];
        // Unchanged poll is a no-op so React keeps the scroll container mounted.
        setEntries((prev) => (registryEntriesEqual(prev, next) ? prev : next));
        if (quiet) setErr((prev) => (prev === null ? prev : null));
      } else if (registryResp.status !== 404) {
        const msg = `Failed to load registry (${registryResp.status})`;
        setErr((prev) => (prev === msg ? prev : msg));
      }
    } catch (e: unknown) {
      if (seq !== loadSeq.current) return;
      const msg = e instanceof Error ? e.message : "Network error";
      setErr((prev) => (prev === msg ? prev : msg));
    } finally {
      if (seq === loadSeq.current && !quiet) setLoading(false);
    }
  }, []);

  // Initial load when panel opens; polling while expanded + visible.
  useEffect(() => {
    if (!expanded) return;

    void load();

    let timer: ReturnType<typeof setInterval> | null = null;

    const startPolling = () => {
      // Quiet polls: no spinner, and setEntries is a no-op when data is unchanged.
      if (timer === null) timer = setInterval(() => void load({ quiet: true }), 5_000);
    };
    const stopPolling = () => {
      if (timer !== null) {
        clearInterval(timer);
        timer = null;
      }
    };
    const onVisibility = () => {
      if (document.hidden) {
        stopPolling();
      } else {
        void load({ quiet: true });
        startPolling();
      }
    };
    // Also refetch when the window regains focus while already visible
    // (covers alt-tab / dock-click without a tab switch).
    const onFocus = () => {
      if (!document.hidden) {
        void load({ quiet: true });
        startPolling();
      }
    };

    if (!document.hidden) startPolling();
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("focus", onFocus);
    return () => {
      stopPolling();
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("focus", onFocus);
    };
  }, [expanded, load]);

  async function handlePatchHandle(
    canonical_id: string,
    handle: string,
  ) {
    const resp = await fetch(
      `/api/agents/registry/${encodeURIComponent(canonical_id)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ handle }),
        credentials: "include",
      },
    );
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      throw new Error((err as { error?: string }).error ?? `HTTP ${resp.status}`);
    }
    await load({ quiet: true });
  }

  async function handleAction(
    canonical_id: string,
    action: "approve" | "reject" | "suspend" | "reactivate" | "revoke",
  ) {
    await registryAction(canonical_id, action);
    await load({ quiet: true });
  }

  // Reloads the registry after a per-project grant revoke (taOS #2985 Part 2).
  function handleGrantRevoked() {
    void load({ quiet: true });
  }

  const pendingCount = entries.filter((e) => e.status === "pending").length;
  // Anything not explicitly retired (revoked/rejected/suspended) is visible
  // by default so future RegistryStatus values are never silently hidden.
  const retiredEntries = entries.filter(
    (e) => e.status === "revoked" || e.status === "rejected" || e.status === "suspended",
  );
  const knownVisibleEntries = entries.filter(
    (e) => !retiredEntries.includes(e) && (e.status === "active" || e.status === "pending"),
  );
  // Catch-all for any RegistryStatus values not in the known groups above.
  const otherEntries = entries.filter(
    (e) => !retiredEntries.includes(e) && e.status !== "active" && e.status !== "pending",
  );
  const [retiredExpanded, setRetiredExpanded] = useState(false);

  return (
    <section className="mt-4" aria-label="Agent registry">
      <button
        onClick={() => setExpanded((v) => !v)}
        className="flex items-center gap-2 text-xs text-shell-text-secondary hover:text-shell-text transition-colors mb-2 w-full"
        aria-expanded={expanded}
        aria-controls="agent-registry-panel"
      >
        <ChevronRight
          size={14}
          className={`transition-transform shrink-0 ${expanded ? "rotate-90" : ""}`}
          aria-hidden
        />
        <ShieldCheck size={13} aria-hidden />
        <span>Agent Registry</span>
        {entries.length > 0 && (
          <span className="text-shell-text-tertiary">({entries.length})</span>
        )}
        {pendingCount > 0 && (
          <span
            className="ml-1 px-1.5 py-0.5 rounded-full text-[10px] font-medium bg-amber-500/25 text-amber-300 border border-amber-500/30"
            aria-label={`${pendingCount} pending approval`}
          >
            {pendingCount} pending
          </span>
        )}
      </button>

      <div
        id="agent-registry-panel"
        className={`space-y-2 ${expanded ? "" : "hidden"}`}
      >
        {loading ? (
          <div className="flex items-center gap-2 text-xs text-shell-text-tertiary py-2">
            <RefreshCw size={12} className="animate-spin" aria-hidden />
            Loading registry…
          </div>
        ) : err ? (
          <p className="text-xs text-red-400" role="alert">{err}</p>
        ) : entries.length === 0 ? (
          <p className="text-xs text-shell-text-tertiary py-1">
            No registered agents yet.
          </p>
        ) : (
          <>
            {/* Active + Pending: always visible */}
            {knownVisibleEntries.map((entry) => (
              <RegistryEntryRow
                key={entry.canonical_id}
                entry={entry}
                isAdmin={isAdmin}
                currentUserId={currentUserId}
                onAction={handleAction}
                onAssign={setAssignEntry}
                onGrants={setGrantsEntry}
                onPatchHandle={handlePatchHandle}
                onRevoke={handleGrantRevoked}
              />
            ))}

            {/* Other: catch-all for unknown RegistryStatus values */}
            {otherEntries.length > 0 && (
              <section className="mt-2" aria-label="Other registry entries">
                <div className="flex items-center gap-2 text-xs text-shell-text-tertiary mb-2">
                  <Archive size={12} aria-hidden />
                  Other ({otherEntries.length})
                </div>
                <div className="space-y-2">
                  {otherEntries.map((entry) => (
                    <RegistryEntryRow
                      key={entry.canonical_id}
                      entry={entry}
                      isAdmin={isAdmin}
                      currentUserId={currentUserId}
                      onAction={handleAction}
                      onAssign={setAssignEntry}
                      onGrants={setGrantsEntry}
                      onPatchHandle={handlePatchHandle}
                      onRevoke={handleGrantRevoked}
                    />
                  ))}
                </div>
              </section>
            )}

            {/* Retired: collapsed by default */}
            {retiredEntries.length > 0 && (
              <section className="mt-2" aria-label="Retired registry entries">
                <button
                  onClick={() => setRetiredExpanded((v) => !v)}
                  className="flex items-center gap-2 text-xs text-shell-text-tertiary hover:text-shell-text-secondary transition-colors mb-2"
                  aria-expanded={retiredExpanded}
                  aria-controls="retired-registry-panel"
                >
                  <ChevronRight
                    size={13}
                    className={`transition-transform shrink-0 ${retiredExpanded ? "rotate-90" : ""}`}
                    aria-hidden
                  />
                  <Archive size={12} aria-hidden />
                  Retired ({retiredEntries.length})
                </button>
                <div
                  id="retired-registry-panel"
                  className={`space-y-2 ${retiredExpanded ? "" : "hidden"}`}
                >
                  {retiredEntries.map((entry) => (
                    <RegistryEntryRow
                      key={entry.canonical_id}
                      entry={entry}
                      isAdmin={isAdmin}
                      currentUserId={currentUserId}
                      onAction={handleAction}
                      onAssign={setAssignEntry}
                      onGrants={setGrantsEntry}
                      onPatchHandle={handlePatchHandle}
                      onRevoke={handleGrantRevoked}
                    />
                  ))}
                </div>
              </section>
            )}
          </>
        )}
        <PendingAgentInvites
          active={expanded}
          refreshKey={invitesNonce}
          isAdmin={isAdmin}
        />
        <GovernanceAuditPanel isAdmin={isAdmin} />
      </div>

      {isAdmin && inviteProjectId && (
        <InviteAgentDialog
          projectId={inviteProjectId}
          onClose={() => {
            setInviteProjectId(null);
            setInvitesNonce((n) => n + 1);
          }}
        />
      )}
      {isAdmin && invitePickerOpen && (
        <InviteExternalAgentPicker
          onCancel={() => {
            setInvitePickerOpen(false);
            setInvitesNonce((n) => n + 1);
          }}
          onPick={(pid) => {
            setInvitePickerOpen(false);
            setInviteProjectId(pid);
          }}
        />
      )}
      {assignEntry && (
        <AssignAgentToProjectDialog
          entry={assignEntry}
          onClose={() => setAssignEntry(null)}
        />
      )}
      {grantsEntry && (
        <AgentGrantsPanel
          target={{
            canonical_id: grantsEntry.canonical_id,
            handle: grantsEntry.handle,
            display_name: grantsEntry.display_name,
          }}
          onClose={() => setGrantsEntry(null)}
        />
      )}
      {isAdmin && (
        <button
          type="button"
          onClick={() => setInvitePickerOpen(true)}
          className="mt-2 px-3 py-1 text-xs bg-blue-600 rounded hover:bg-blue-500 transition-colors"
          aria-label="Invite external agent"
        >
          Invite external agent
        </button>
      )}
    </section>
  );
}
