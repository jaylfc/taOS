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

export async function deleteSecret(secretName: string): Promise<void> {
  await fetch(
    `/api/secrets/${encodeURIComponent(secretName)}`,
    withCsrf({ method: "DELETE", credentials: "include", headers: { Accept: "application/json" } }),
  );
}

/**
 * Add a provider: if a key is given, save it first; if saving fails, stop before
 * calling POST /api/providers. If POST /api/providers fails after saving a new
 * key, roll back the newly created secret.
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
    const res = await fetch(
      "/api/providers",
      withCsrf({
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(payload),
      }),
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(
        (err as { error?: string; detail?: string }).error ||
          (err as { detail?: string }).detail ||
          `Could not add provider (${res.status})`,
      );
    }
  } catch (e) {
    if (createdSecret) {
      await deleteSecret(createdSecret).catch(() => {});
    }
    throw e;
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
  const res = await fetch(
    `/api/providers/${encodeURIComponent(name)}`,
    withCsrf({
      method: "PATCH",
      credentials: "include",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(patch),
    }),
  );
  if (!res.ok) throw new Error(await refusal(res, `Could not update provider (${res.status})`));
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
    if (createdNew) await deleteSecret(secretName).catch(() => {});
    throw e;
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
