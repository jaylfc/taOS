// Shared request helpers for the Secrets app mutations (PR 5182 review round).
// Kept in their own module so SecretsApp.tsx stays within its file-size
// baseline while gaining timeout, stale-response, and name-validation guards.

/** Names that URL normalization would collapse away from the named route. */
export function isInvalidSecretName(name: string): boolean {
  const trimmed = name.trim();
  return trimmed === "." || trimmed === "..";
}

export const INVALID_SECRET_NAME_MESSAGE =
  'Names "." and ".." cannot be used as a secret name';

/** Mutations must not hang the dialog forever: 10s deadline like the list. */
export const MUTATION_TIMEOUT_MS = 10_000;

/**
 * fetch for a mutation with a deadline. Aborting the request rejects the
 * promise, so the caller's existing catch path shows an error and releases
 * the busy state instead of leaving the dialog stuck saving forever.
 */
export async function fetchSecretMutation(
  url: string,
  init: RequestInit,
): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), MUTATION_TIMEOUT_MS);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Drop every cached audit-panel state for a secret name (open panel, loading,
 * entries, errors) after a delete, so a secret recreated under the same name
 * does not open with the deleted secret's access log already showing.
 */
export function clearAuditStateFor<T>(
  name: string,
  set: {
    setAuditOpenFor: (fn: (cur: string | null) => string | null) => void;
    setAuditLoading: (fn: (cur: string | null) => string | null) => void;
    setAuditEntries: (fn: (prev: Record<string, T[]>) => Record<string, T[]>) => void;
    setAuditErrors: (fn: (prev: ReadonlySet<string>) => ReadonlySet<string>) => void;
  },
): void {
  set.setAuditOpenFor((cur) => (cur === name ? null : cur));
  set.setAuditLoading((cur) => (cur === name ? null : cur));
  set.setAuditEntries((prev) => {
    if (!Object.hasOwn(prev, name)) return prev;
    const next = { ...prev };
    delete next[name];
    return next;
  });
  set.setAuditErrors((prev) => {
    if (!prev.has(name)) return prev;
    const next = new Set(prev);
    next.delete(name);
    return next;
  });
}

/** Read an error message out of a failed response body, with a status fallback. */
export async function readError(res: Response, fallback: string): Promise<string> {
  try {
    const data = await res.json();
    if (data && typeof data === "object") {
      const msg = (data as Record<string, unknown>).error ?? (data as Record<string, unknown>).detail;
      if (typeof msg === "string" && msg.trim()) return msg;
    }
  } catch { /* ignore parse errors */ }
  return `${fallback} (${res.status})`;
}
