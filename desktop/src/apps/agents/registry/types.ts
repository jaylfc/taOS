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

export function relativeTime(ts: string | null): string {
  if (!ts) return "unknown";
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

export const STATUS_STYLES: Record<RegistryStatus, string> = {
  pending: "bg-[var(--color-shell-hue-orange)]/20 text-[var(--color-shell-hue-orange)] border-[var(--color-shell-hue-orange)]/30",
  active: "bg-[var(--color-shell-hue-green)]/20 text-[var(--color-shell-hue-green)] border-[var(--color-shell-hue-green)]/30",
  suspended: "bg-[var(--color-shell-hue-orange)]/20 text-[var(--color-shell-hue-orange)] border-[var(--color-shell-hue-orange)]/30",
  rejected: "bg-shell-danger/20 text-[var(--color-shell-hue-red)] border-shell-danger/30",
  revoked: "bg-shell-surface-active text-shell-text-tertiary border-shell-border",
};

export async function registryAction(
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

export interface ScopeRequest {
  id: string;
  canonical_id: string;
  requested_scopes: string[];
  project_id: string | null;
  reason: string;
  status: string;
  created_ts: string;
}
