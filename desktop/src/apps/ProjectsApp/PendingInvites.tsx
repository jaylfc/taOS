import { useEffect, useState } from "react";

/* ------------------------------------------------------------------ */
/*  Pending invites: shared type, fetch/revoke helpers and list UI.    */
/*                                                                     */
/*  Extracted from InviteAgentDialog (#2067): pending invites used to  */
/*  be visible only inside the mint dialog. The same list logic now    */
/*  backs the project Members screen and the Agents app registry, so   */
/*  an invite can be found (and cancelled) where people actually look. */
/* ------------------------------------------------------------------ */

export interface PendingInvite {
  invite_id: string;
  scopes: string[];
  status: string;
  expires_ts: number;
  redeemed_by?: string | null;
  kind?: string;
  created_ts?: number;
  pin_required?: boolean;
  display_name?: string | null;
  contact_id?: string | null;
  /** Owning project (aggregate view only); null for OS-level invites. */
  project_id?: string | null;
  project_name?: string | null;
}

export function formatCountdown(remainingSecs: number): string {
  if (remainingSecs <= 0) return "expired";
  const m = Math.floor(remainingSecs / 60);
  const s = remainingSecs % 60;
  if (m >= 1) return `${m}m ${s}s`;
  return `${s}s`;
}

export function statusChipLabel(status: string, redeemedBy: string | null): string {
  if (status === "redeemed" && redeemedBy) return `redeemed by ${redeemedBy}`;
  return status;
}

export function statusChipClass(status: string): string {
  switch (status) {
    case "pending":
      return "bg-shell-surface-active text-(--color-shell-hue-blue)";
    case "redeemed":
      return "bg-shell-surface-active text-(--color-shell-hue-green)";
    case "revoked":
      return "bg-shell-surface-active text-(--color-shell-hue-red)";
    case "expired":
      return "bg-shell-surface-active text-shell-text/70";
    default:
      return "bg-shell-surface-active text-shell-text";
  }
}

export function kindChipLabel(kind: string | undefined): string {
  switch (kind) {
    case "collab":
      return "collab";
    case "cloud_agent":
      return "cloud agent";
    default:
      return "agent";
  }
}

export function kindChipClass(kind: string | undefined): string {
  switch (kind) {
    case "collab":
      return "bg-shell-surface-active text-(--color-shell-hue-purple)";
    case "cloud_agent":
      return "bg-shell-surface-active text-(--color-shell-hue-teal)";
    default:
      return "bg-shell-surface-active text-(--color-shell-hue-blue)";
  }
}

/** Ticking clock (epoch seconds) for expiry countdowns. */
export function useNowSeconds(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Math.floor(Date.now() / 1000));
  useEffect(() => {
    const t = setInterval(() => setNow(Math.floor(Date.now() / 1000)), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return now;
}

export async function fetchProjectInvites(projectId: string): Promise<PendingInvite[]> {
  try {
    const r = await fetch(`/api/projects/${projectId}/invites`, { credentials: "include" });
    if (!r.ok) return [];
    const rows = await r.json();
    return Array.isArray(rows) ? (rows as PendingInvite[]) : [];
  } catch {
    return [];
  }
}

export async function revokeProjectInvite(projectId: string, inviteId: string): Promise<boolean> {
  try {
    const r = await fetch(`/api/projects/${projectId}/invites/${inviteId}`, {
      method: "DELETE",
      credentials: "include",
    });
    return r.ok || r.status === 204;
  } catch {
    return false;
  }
}

/**
 * Cross-project aggregate of pending agent invites for the Agents app
 * (GET /api/agents/invites/pending, admin-gated). Returns null when the
 * caller cannot see it (e.g. 403 for non-admins) so the surface can hide
 * instead of erroring.
 */
export async function fetchPendingAgentInvites(): Promise<PendingInvite[] | null> {
  try {
    const r = await fetch("/api/agents/invites/pending", { credentials: "include" });
    if (!r.ok) return null;
    const rows = await r.json();
    return Array.isArray(rows) ? (rows as PendingInvite[]) : null;
  } catch {
    return null;
  }
}

/**
 * Per-owner pending agent invites for the Agents app
 * (GET /api/agents/invites/pending/mine, not admin-gated). Returns the
 * caller's own pending invites, or null when the caller cannot see them.
 */
export async function fetchPendingAgentInvitesMine(): Promise<PendingInvite[] | null> {
  try {
    const r = await fetch("/api/agents/invites/pending/mine", {
      credentials: "include",
    });
    if (!r.ok) return null;
    const rows = await r.json();
    return Array.isArray(rows) ? (rows as PendingInvite[]) : null;
  } catch {
    return null;
  }
}

/** Cancel an invite from the aggregate view: the DELETE route depends on
 *  whether the invite is project-scoped or OS-level. */
export async function revokePendingAgentInvite(invite: PendingInvite): Promise<boolean> {
  if (invite.project_id) {
    return revokeProjectInvite(invite.project_id, invite.invite_id);
  }
  try {
    const r = await fetch(`/api/agents/invites/${invite.invite_id}`, {
      method: "DELETE",
      credentials: "include",
    });
    return r.ok || r.status === 204;
  } catch {
    return false;
  }
}

export function PendingInvitesList({
  invites,
  onRevoke,
  onOpenProject,
  emptyText = "No pending invites",
}: {
  invites: PendingInvite[];
  onRevoke: (invite: PendingInvite) => void;
  onOpenProject?: (invite: PendingInvite) => void;
  emptyText?: string;
}) {
  const now = useNowSeconds();
  if (invites.length === 0) {
    return <p className="text-xs text-shell-text/70">{emptyText}</p>;
  }
  return (
    <ul className="space-y-1" aria-label="Pending invites">
      {invites.map((inv) => {
        const remaining = Math.floor(inv.expires_ts) - now;
        return (
          <li
            key={inv.invite_id}
            className="flex flex-col gap-1 text-xs rounded-2xl bg-shell-surface px-3 py-2 md:flex-row md:items-center md:justify-between md:gap-2"
          >
            <div className="min-w-0 flex flex-wrap items-center gap-1.5">
              <span className="font-mono">{inv.invite_id}</span>
              {inv.display_name && <span className="text-shell-text">{inv.display_name}</span>}
              {inv.contact_id && <span className="text-shell-text/70">{inv.contact_id}</span>}
              <span
                className={`px-1.5 py-0.5 rounded text-[10px] uppercase tracking-wide ${kindChipClass(inv.kind)}`}
              >
                {kindChipLabel(inv.kind)}
              </span>
              {inv.pin_required && (
                <span className="px-1.5 py-0.5 rounded text-[10px] uppercase tracking-wide bg-shell-surface-active text-(--color-shell-hue-orange)">
                  PIN required
                </span>
              )}
              {inv.scopes.map((scope) => (
                <span
                  key={scope}
                  className="px-1.5 py-0.5 rounded text-[10px] bg-shell-surface-active text-shell-text"
                >
                  {scope}
                </span>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {typeof inv.created_ts === "number" && (
                <span
                  className="text-shell-text/70"
                  title={new Date(inv.created_ts * 1000).toISOString()}
                >
                  Created {new Date(inv.created_ts * 1000).toLocaleString()}
                </span>
              )}
              <span className="tabular-nums text-shell-text/70" title="Time until expiry">
                {formatCountdown(remaining)}
              </span>
              <span
                className={`px-1.5 py-0.5 rounded text-[10px] uppercase tracking-wide ${statusChipClass(inv.status)}`}
              >
                {statusChipLabel(inv.status, inv.redeemed_by ?? null)}
              </span>
              {inv.project_id ? (
                onOpenProject ? (
                  <button
                    type="button"
                    onClick={() => onOpenProject(inv)}
                    className="text-xs text-accent-strong hover:underline"
                    aria-label={`Open project ${inv.project_name || inv.project_id}`}
                  >
                    {inv.project_name || inv.project_id}
                  </button>
                ) : (
                  <span className="text-shell-text/70">{inv.project_name || inv.project_id}</span>
                )
              ) : inv.project_id === null ? (
                <span className="text-shell-text/70">OS-level</span>
              ) : null}
              <button
                type="button"
                onClick={() => onRevoke(inv)}
                className="min-h-8 rounded-full px-2 text-xs font-semibold text-shell-danger hover:underline max-md:min-h-11"
                aria-label={`Cancel invite ${inv.invite_id}`}
              >
                Cancel
              </button>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
