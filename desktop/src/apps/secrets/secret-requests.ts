// Shared request helpers for the Secrets app mutations (PR 5182 review round).
// Kept in their own module so SecretsApp.tsx stays within its file-size
// baseline while gaining timeout, stale-response, and name-validation guards.

import type { Secret } from "../SecretsApp";
import { MASKED } from "./AddEditDialog";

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
 * Send a mutation with a deadline: null when the server did it, else the
 * message to show. The deadline covers the error body too, so a refusal whose
 * reason never arrives cannot leave the dialog busy. No answer at all rejects.
 */
export async function sendSecretMutation(
  url: string,
  init: RequestInit,
  fallback: string,
): Promise<string | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), MUTATION_TIMEOUT_MS);
  try {
    const res = await fetch(url, { ...init, signal: controller.signal });
    return res.ok ? null : await readError(res, fallback);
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
async function readError(res: Response, fallback: string): Promise<string> {
  try {
    const data = await res.json();
    if (data && typeof data === "object") {
      const msg = (data as Record<string, unknown>).error ?? (data as Record<string, unknown>).detail;
      if (typeof msg === "string" && msg.trim()) return msg;
    }
  } catch { /* ignore parse errors */ }
  return `${fallback} (${res.status})`;
}

/** The list with the value of `name` behind its mask again. */
export function hideValue(secrets: Secret[], name: string): Secret[] {
  return secrets.map((s) => (s.name === name ? { ...s, value: MASKED, revealed: false } : s));
}

/** Starts a new round for `name`: every answer of an earlier round is now stale. Returns whether this round is still the newest. */
export function newRound(rounds: Map<string, number>, name: string): () => boolean {
  const round = (rounds.get(name) ?? 0) + 1;
  rounds.set(name, round);
  return () => rounds.get(name) === round;
}
