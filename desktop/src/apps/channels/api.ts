// What the controller answers (routes/channels.py, channel_hub.py, secrets.py), read in one place.
import type { Channel, Everything, Kind } from "./types";

type Raw = Record<string, unknown>;
const list = (v: unknown): Raw[] => (Array.isArray(v) ? (v as Raw[]) : []);
const text = (v: unknown): string => (typeof v === "string" || typeof v === "number" ? String(v) : "");
const record = (v: unknown): Raw => (v && typeof v === "object" && !Array.isArray(v) ? (v as Raw) : {});

/** `status` 0: no answer came. The words of the controller are never shown: they can repeat what was typed. */
export class Refused extends Error {
  constructor(readonly status: number) {
    super(status === 403 ? "You may not do that for this agent."
      : status === 404 ? "That channel no longer exists."
      : status === 0 || status >= 500 ? "The controller did not answer properly. It may have been done, so check the list."
      : "The controller did not accept that.");
  }
  /** It is not known whether it was done. */
  get unclear() { return this.status === 0 || this.status >= 500; }
}

export const words = (e: unknown): string => (e instanceof Error ? e.message : "Something went wrong.");

async function ask(url: string, method = "GET", body?: object): Promise<unknown> {
  const res = await fetch(url, {
    method,
    headers: { Accept: "application/json", ...(body && { "Content-Type": "application/json" }) },
    body: body && JSON.stringify(body),
  }).catch(() => { throw new Refused(0); });
  if (!res.ok) throw new Refused(res.status);
  return res.json().catch(() => { throw new Refused(0); });
}

const readKind = ([id, k]: [string, unknown]): Kind => {
  const def = record(k);
  return {
    id, name: text(def.name) || id, description: text(def.description), advanced: def.difficulty === "advanced",
    fields: list(def.config_fields).map((f) => ({
      name: text(f.name), label: (text(f.label) || text(f.name)).replace(" (from Secrets)", ""), required: f.required === true, start: text(f.default),
      type: f.type === "secret-select" ? "secret" : f.type === "number" || f.type === "url" ? f.type : "text",
    })),
  };
};

export async function getEverything(): Promise<Everything> {
  const [channels, kinds, secrets, agents, status] = await Promise.all([
    ask("/api/channels"),
    ask("/api/channels/types"),
    ask("/api/secrets").catch((e: Refused) => { if (e.status === 403) return null; throw e; }),
    ask("/api/agents"),
    ask("/api/channel-hub/status").catch(() => null),
  ]);
  return {
    channels: list(channels).map((c) => ({
      id: c.id as number, agent: text(c.agent_name), kind: text(c.type), enabled: c.enabled === true, config: record(c.config),
    })),
    kinds: Object.entries(record(kinds)).map(readKind),
    secrets: secrets === null ? null : list(secrets).map((s) => text(s.name)),
    agents: list(agents).map((a) => ({ name: text(a.name), title: text(a.display_name) || text(a.name) })).filter((a) => a.name),
    running: status === null ? null : Object.values(record(record(status).connectors)).map(record).map((c) => ({ platform: text(c.platform), agent: text(c.agent) })),
  };
}

export const switchChannel = (id: number, enabled: boolean) => ask(`/api/channels/${id}/toggle`, "POST", { enabled });

export const removeChannel = (c: Channel) =>
  ask(`/api/channels/${encodeURIComponent(c.agent)}/${encodeURIComponent(c.kind)}`, "DELETE");

/** Saves a token under a free name: one that exists is never written over. */
async function saveToken(agent: string, kind: string, field: string, token: string): Promise<string> {
  const base = `channel-${kind}-${agent}-${field.replace("_secret", "")}`.toLowerCase().replace(/[^a-z0-9]+/g, "-");
  for (let n = 1; ; n++) {
    const name = n === 1 ? base : `${base}-${n}`;
    try {
      await ask("/api/secrets", "POST", { name, value: token });
      return name;
    } catch (e) {
      if (!(e instanceof Refused) || e.status !== 409 || n === 20) throw e;
    }
  }
}

/** Each token goes to Secrets once and the channel keeps its name. The controller switches a saved channel on, so
 *  one that was off is switched off again. Answers the new id, and `check` when that last step failed. */
export async function saveChannel({ agent, kind, config, tokens, off }: {
  agent: string; kind: string; config: Record<string, unknown>; tokens: Record<string, string>; off: boolean;
}): Promise<{ id: number; check: boolean }> {
  const all = { ...config };
  const made: string[] = [];
  let id: number;
  try {
    for (const [field, token] of Object.entries(tokens)) made.push((all[field] = await saveToken(agent, kind, field, token)) as string);
    id = record(await ask("/api/channels", "POST", { agent_name: agent, type: kind, config: all })).id as number;
  } catch (e) {
    // with no clear answer the channel may be there and need them
    if (!(e instanceof Refused && e.unclear)) await Promise.all(made.map((n) => ask(`/api/secrets/${encodeURIComponent(n)}`, "DELETE").catch(() => {})));
    throw e;
  }
  const check = off && await switchChannel(id, false).then(() => false, () => true);
  return { id, check };
}
