/** Mirrors DenyScopeBody.reason's max_length on the scope-request deny route. */
export const DENY_REASON_MAX = 2000;

/** How long to wait for the vocabulary before treating silence as a failure. */
export const VOCAB_TIMEOUT_MS = 10_000;

/** Server-published scope vocabulary: every grantable scope, plus the subset
 *  that is meaningless without a project binding. */
export const SCOPE_VOCABULARY_URL = "/api/agents/scope-vocabulary";

export interface ProjectOption {
  id: string;
  name: string;
}

/** Difference between the requested scope set and the granted scope set. */
export function computeScopeDiff(
  requested: readonly string[],
  granted: readonly string[],
) {
  const r = new Set(requested);
  const g = new Set(granted);
  return {
    dropped: requested.filter((s) => !g.has(s)),
    added: granted.filter((s) => !r.has(s)),
  };
}

/** Pull the consent payload out of a notification's `data` field.
 * Returns null when the shape is missing. */
export function consentPayload(
  data: Record<string, unknown> | undefined,
): {
  requestId: string;
  scopes: string[];
  projectId?: string;
  canonicalId?: string;
  humanDuration?: string;
  harness?: string;
} | null {
  if (!data) return null;
  const requestId = data.request_id;
  if (typeof requestId !== "string") return null;
  const raw = data.requested_scopes;
  const scopes = Array.isArray(raw)
    ? raw.filter((s): s is string => typeof s === "string")
    : [];
  const projectId = typeof data.project_id === "string" ? data.project_id : undefined;
  const canonicalId = typeof data.canonical_id === "string" ? data.canonical_id : undefined;
  const humanDuration =
    typeof data.human_duration === "string" ? data.human_duration : undefined;
  const harness = typeof data.framework === "string" ? data.framework : undefined;
  return { requestId, scopes, projectId, canonicalId, humanDuration, harness };
}
