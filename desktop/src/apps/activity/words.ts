import { machineName, type Computers, type MachineRow } from "@/lib/machines";
import { workerStatus } from "@/lib/cluster";
import type { ModelActivityEvent } from "@/lib/model-activity-api";
import { feedKey } from "./loaded-models";
import type { Activity } from "./use-activity-data";
import type { LoadedModel, Page } from "./types";

/** `open`: when each request without a finish began. */
export interface ModelState { open: number[]; last: number; rate?: number }
/** By feedKey: the same name on two backends is two models. */
export type ModelStates = Record<string, ModelState>;

export const stateOf = (m: LoadedModel, states: ModelStates) => states[m.feedKey ?? ""];

/** A request that started this long ago with no finish was lost, not running. */
const STALE_S = 600;
const recent = (open: number[], now: number) => open.filter((since) => now - since < STALE_S);

/** What each model is doing, as far as the events tell. They carry no request
 *  id and the feed forgets old ones, so a finish may belong to a start it no
 *  longer holds: `open` can miss a running request. So "answering" can be said
 *  from it, "idle" never. */
export function modelStates(events: ModelActivityEvent[]): ModelStates {
  const out: ModelStates = {};
  for (const ev of [...events].sort((a, b) => a.seq - b.seq)) {
    if (!ev.model) continue;
    const s = (out[feedKey(ev.worker, ev.backend, ev.model)] ??= { open: [], last: 0 });
    s.open = recent(s.open, ev.ts);
    if (ev.event === "request.start") {
      s.open.push(ev.ts);
    } else if (ev.event === "request.finish") {
      // which one is not known: what stays is the one that expires first
      s.open.pop();
      if (typeof ev.token_rate === "number") s.rate = ev.token_rate;
    } else if (ev.event === "model.unload" || ev.event === "model.evict") {
      s.open = [];
    }
    s.last = ev.ts;
  }
  return out;
}

const isAnswering = (s: ModelState | undefined, now: number) => !!s && recent(s.open, now).length > 0;

export function answering(models: LoadedModel[], states: ModelStates, now: number): number {
  return new Set(models.filter((m) => isAnswering(stateOf(m, states), now)).map((m) => m.feedKey)).size;
}

export function ago(seconds: number): string {
  if (seconds < 60) return "under a minute";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min`;
  return `${Math.floor(seconds / 3600)} h`;
}

/** The line under a loaded model: only what is known about it. */
export function doing(model: LoadedModel, state: ModelState | undefined, now: number): string {
  const parts: string[] = [];
  if (isAnswering(state, now)) {
    parts.push("Answering");
  } else {
    if (model.purpose) parts.push(model.purpose);
    if (state && state.last > 0) parts.push(`last seen active ${ago(Math.max(0, now - state.last))} ago`);
  }
  if (state?.rate) parts.push(`last answer ${Math.round(state.rate)} tokens a second`);
  if (parts.length === 0 && model.backend) parts.push(model.backend);
  return parts.join(", ");
}

export type JobKind = "image" | "memory" | "chat" | "other";

export function job(capability: string): { text: string; kind: JobKind } {
  const c = String(capability || "").toLowerCase();
  if (c.includes("image")) return { text: "Making a picture", kind: "image" };
  if (c.includes("embed")) return { text: "Reading into memory", kind: "memory" };
  if (c.includes("chat") || c.includes("llm")) return { text: "Answering a chat", kind: "chat" };
  return { text: capability || "A job", kind: "other" };
}

export const controllerName = (data: MachineRow | null, computers: Computers) =>
  machineName({ ...(data ?? {}), is_controller: true }, computers);

/** A list that could not be read again is not told as today's. */
const stale = ({ long, short }: { long: string; short: string }) => {
  const old = (text: string) => `Last read: ${text.charAt(0).toLowerCase()}${text.slice(1)}`;
  return { long: old(long), short: old(short) };
};

/** The one live line of each section. Empty until the data behind it is there:
 *  unknown is never written as zero. */
export function sectionLines(a: Activity, states: ModelStates, now: number) {
  const lines: Record<Exclude<Page, "now">, { long: string; short: string }> = {
    models: { long: "", short: "" }, jobs: { long: "", short: "" },
    devices: { long: "", short: "" }, programs: { long: "", short: "" },
  };
  if (a.models) {
    const n = a.models.length;
    const base = n === 0 ? "Nothing in memory" : `${n} in memory`;
    const busy = answering(a.models, states, now);
    lines.models = { long: busy ? `${base}, ${busy} answering` : base, short: base };
    if (a.modelsFailed) lines.models = stale({ long: base, short: base });
  }
  if (a.scheduler) {
    const text = a.scheduler.active ? `${a.scheduler.active} running` : "Nothing running";
    lines.jobs = { long: text, short: text };
    if (a.jobsFailed) lines.jobs = stale(lines.jobs);
  }
  if (a.workers) {
    const all = a.workers.map((w) => workerStatus(w));
    const online = all.filter((s) => s === "online").length;
    const unknown = all.filter((s) => s === "unknown").length;
    const away = all.length - online - unknown;
    lines.devices = all.length === 0
      ? { long: "No devices yet", short: "None" }
      : {
          long: [`${online} online`, away && `${away} away`, unknown && `${unknown} unknown`].filter(Boolean).join(", "),
          short: `${online} online`,
        };
    if (a.workersFailed) lines.devices = stale(lines.devices);
  }
  const top = [...(a.data?.processes ?? [])].sort((x, y) => y.rss_mb - x.rss_mb)[0];
  if (top) lines.programs = { long: `${top.name} uses the most memory`, short: top.name };
  return lines;
}
