export interface GrantRow {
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
export function responseErrorMessage(body: unknown, status: number): string {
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
export function isGrantExpired(expiresAt: string | null, now: number): boolean {
  if (!expiresAt) return false;
  const ts = Date.parse(expiresAt);
  // An unparseable timestamp is not evidence of expiry; leave it as before.
  return !Number.isNaN(ts) && ts <= now;
}

export async function revokeAgentScopeFromProject(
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
