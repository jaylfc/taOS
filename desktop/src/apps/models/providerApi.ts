import { withCsrf } from "@/lib/csrf";
import type { AgentSummary, Provider, TestResult } from "./types";

const MAX_SECRET_ATTEMPTS = 6;

export function providerModelIds(p: Provider): string[] {
  const out: string[] = [];
  for (const m of p.models ?? []) {
    if (m.id) out.push(String(m.id));
    if (m.name) out.push(String(m.name));
  }
  if (p.model) out.push(p.model);
  return out;
}

export function agentsUsingProvider(p: Provider, agents: AgentSummary[]): string[] {
  const mine = new Set(providerModelIds(p));
  if (mine.size === 0) return [];
  const names: string[] = [];
  for (const a of agents) {
    const uses =
      (a.model && mine.has(a.model)) ||
      (a.permitted_models ?? []).some((m) => mine.has(m));
    if (uses) names.push(a.display_name || a.name);
  }
  return names;
}

export function otherProvidersUsingSecret(
  providers: Provider[],
  secret: string | undefined,
  excludeName: string,
): string[] {
  if (!secret) return [];
  return providers
    .filter((p) => p.name !== excludeName && p.api_key_secret === secret)
    .map((p) => p.name);
}

/**
 * Save a new API key secret under `provider-<name>-key`, trying `-2`, `-3`, ...
 * on 409 so an existing secret is never overwritten. Throws if the key cannot
 * be saved so the caller stops the add.
 */
export async function saveNewSecret(providerName: string, key: string): Promise<string> {
  const trimmed = key.trim();
  for (let attempt = 1; attempt <= MAX_SECRET_ATTEMPTS; attempt++) {
    const secretName =
      attempt === 1
        ? `provider-${providerName}-key`
        : `provider-${providerName}-key-${attempt}`;
    const res = await fetch(
      "/api/secrets",
      withCsrf({
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({
          name: secretName,
          value: trimmed,
          category: "api-key",
          description: `API key for ${providerName} provider`,
          agents: [],
        }),
      }),
    );
    if (res.ok) return secretName;
    if (res.status === 409) continue;
    const body = await res.json().catch(() => ({}));
    throw new Error(
      (body as { error?: string; detail?: string }).error ||
        (body as { detail?: string }).detail ||
        `Could not save API key (${res.status})`,
    );
  }
  throw new Error("Could not find a free secret name for this API key.");
}

/** Something was changed or left behind although the save did not finish: the screen needs a new read. */
export class PartialSaveError extends Error {}

/** A provider write that failed. `answered` is false when the server may still carry it out. */
class ProviderWriteError extends Error {
  constructor(
    message: string,
    readonly answered: boolean,
  ) {
    super(message);
  }
}

/** A gateway or a timeout has not refused anything. */
const NOT_AN_ANSWER = new Set([408, 502, 503, 504]);

async function writeProvider(url: string, method: "POST" | "PATCH", body: unknown, fallback: string): Promise<void> {
  let res: Response;
  try {
    res = await fetch(
      url,
      withCsrf({
        method,
        credentials: "include",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(body),
      }),
    );
  } catch (e) {
    throw new ProviderWriteError(e instanceof Error ? e.message : "No answer from the server", false);
  }
  if (!res.ok) {
    throw new ProviderWriteError(await refusal(res, `${fallback} (${res.status})`), !NOT_AN_ANSWER.has(res.status));
  }
}

/** Whether any provider points at this secret, as the server has it now. */
export async function secretUse(secretName: string): Promise<"used" | "unused" | "unknown"> {
  try {
    const res = await fetch("/api/providers", { credentials: "include", headers: { Accept: "application/json" } });
    if (!res.ok) return "unknown";
    const list = await res.json();
    if (!Array.isArray(list)) return "unknown";
    return (list as Provider[]).some((p) => p.api_key_secret === secretName) ? "used" : "unused";
  } catch {
    return "unknown";
  }
}

/**
 * A provider write failed after a new key was saved for it. The key is removed
 * only when the server answered and no provider points at it; otherwise it is
 * kept and the person is told.
 */
async function settleNewSecret(providerName: string, secretName: string, error: unknown): Promise<unknown> {
  const reason = (error instanceof Error ? error.message : "The save failed").replace(/\.+$/, "");
  const use = await secretUse(secretName);
  if (use === "used") {
    return new PartialSaveError(`${reason}. ${providerName} already uses the new key, so the key was kept.`);
  }
  if (use === "unused" && error instanceof ProviderWriteError && error.answered) {
    try {
      await deleteSecret(secretName);
      return error;
    } catch {
      return new PartialSaveError(`${reason}. The unused key could not be removed: it is still saved as ${secretName}.`);
    }
  }
  return new PartialSaveError(
    `${reason}. It is not known whether ${providerName} uses the new key, so it was kept, saved as ${secretName}.`,
  );
}

export async function deleteSecret(secretName: string): Promise<void> {
  const res = await fetch(
    `/api/secrets/${encodeURIComponent(secretName)}`,
    withCsrf({ method: "DELETE", credentials: "include", headers: { Accept: "application/json" } }),
  );
  // 404: it is gone already, which is what was asked for.
  if (!res.ok && res.status !== 404) throw new Error(await refusal(res, `Could not delete the key (${res.status})`));
}

/**
 * Add a provider: if a key is given, save it first; if saving fails, stop before
 * calling POST /api/providers. If POST /api/providers fails after saving a new
 * key, the key is removed only if it is certainly not in use.
 */
export async function addProviderWithKey(
  fields: { name: string; type: string; url: string; priority?: number },
  apiKey: string,
): Promise<void> {
  let createdSecret: string | undefined;
  if (apiKey.trim()) {
    createdSecret = await saveNewSecret(fields.name.trim(), apiKey);
  }
  const payload: Record<string, unknown> = {
    name: fields.name.trim(),
    type: fields.type,
    url: fields.url.trim(),
  };
  if (typeof fields.priority === "number" && Number.isFinite(fields.priority)) {
    payload.priority = fields.priority;
  }
  if (createdSecret) payload.api_key_secret = createdSecret;

  try {
    await writeProvider("/api/providers", "POST", payload, "Could not add provider");
  } catch (e) {
    throw createdSecret ? await settleNewSecret(fields.name.trim(), createdSecret, e) : e;
  }
}

/** The reason the server gave for a refusal, or `fallback` when it gave none. */
async function refusal(res: Response, fallback: string): Promise<string> {
  const body = (await res.json().catch(() => null)) as { error?: unknown; detail?: unknown } | null;
  for (const reason of [body?.error, body?.detail]) {
    if (typeof reason === "string" && reason) return reason;
  }
  return fallback;
}

export async function removeProvider(name: string): Promise<void> {
  const res = await fetch(
    `/api/providers/${encodeURIComponent(name)}`,
    withCsrf({ method: "DELETE", credentials: "include", headers: { Accept: "application/json" } }),
  );
  if (!res.ok) throw new Error(await refusal(res, `Could not remove (${res.status})`));
}

export async function runLifecycle(name: string, action: "start" | "stop", force: boolean): Promise<void> {
  const res = await fetch(
    `/api/providers/${encodeURIComponent(name)}/${action}`,
    withCsrf({
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: action === "stop" ? JSON.stringify({ force }) : undefined,
    }),
  );
  if (!res.ok) throw new Error(await refusal(res, `Could not ${action} engine (${res.status})`));
}

/** Edit a provider in place via PATCH (never delete-and-readd). */
export async function patchProvider(
  name: string,
  patch: Record<string, unknown>,
): Promise<void> {
  await writeProvider(`/api/providers/${encodeURIComponent(name)}`, "PATCH", patch, "Could not update provider");
}

/**
 * Give a provider a new key. With `ownKeyOnly` the key is saved as a new secret
 * for this provider, so others sharing the old one keep it.
 */
export async function replaceProviderKey(provider: Provider, key: string, ownKeyOnly = false): Promise<void> {
  const trimmed = key.trim();
  if (!trimmed) throw new Error("Enter a key first.");
  let secretName = ownKeyOnly ? undefined : provider.api_key_secret;
  let createdNew = false;
  if (secretName) {
    const res = await fetch(
      `/api/secrets/${encodeURIComponent(secretName)}`,
      withCsrf({
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ value: trimmed }),
      }),
    );
    if (!res.ok) {
      throw new Error(`Could not update API key (${res.status})`);
    }
  } else {
    secretName = await saveNewSecret(provider.name, trimmed);
    createdNew = true;
  }
  try {
    await patchProvider(provider.name, { api_key_secret: secretName });
  } catch (e) {
    if (createdNew) throw await settleNewSecret(provider.name, secretName, e);
    const reason = e instanceof Error ? e.message : "no reason given";
    throw new PartialSaveError(`The key was replaced, but ${provider.name} could not be updated: ${reason}`);
  }
}

export async function testProvider(type: string, url: string): Promise<TestResult> {
  const res = await fetch(
    "/api/providers/test",
    withCsrf({
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ type, url }),
    }),
  );
  return (await res.json()) as TestResult;
}
