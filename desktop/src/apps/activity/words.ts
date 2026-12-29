import { machineName, type Computers, type MachineRow } from "@/lib/machines";
import { workerStatus } from "@/lib/cluster";
import type { ModelActivityEvent } from "@/lib/model-activity-api";
import type { Activity } from "./use-activity-data";
import type { LoadedModel, Page } from "./types";

export interface ModelState { open: number; since: number; last: number; rate?: number }

/** A request that started this long ago with no finish was lost, not running. */
const STALE_S = 600;

/** What each model is doing, from the events the feed holds. */
export function modelStates(events: ModelActivityEvent[]): Record<string, ModelState> {
  const out: Record<string, ModelState> = {};
  for (const ev of [...events].sort((a, b) => a.seq - b.seq)) {
    if (!ev.model) continue;
    const s = (out[ev.model] ??= { open: 0, since: 0, last: 0 });
    if (ev.event === "request.start") {
      s.open += 1;
      s.since = ev.ts;
    } else if (ev.event === "request.finish") {
      s.open = Math.max(0, s.open - 1);
      if (typeof ev.token_rate === "number") s.rate = ev.token_rate;
    } else if (ev.event === "model.unload" || ev.event === "model.evict") {
      s.open = 0;
    }
    s.last = ev.ts;
  }
  return out;
}

const isAnswering = (s: ModelState | undefined, now: number) => !!s && s.open > 0 && now - s.since < STALE_S;

export function answering(models: LoadedModel[], states: Record<string, ModelState>, now: number): number {
  return new Set(models.map((m) => m.name).filter((n) => isAnswering(states[n], now))).size;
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
    if (state && state.last > 0) parts.push(`idle for ${ago(Math.max(0, now - state.last))}`);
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

/** The one live line of each section. Empty until the data behind it is there:
 *  unknown is never written as zero. */
export function sectionLines(a: Activity, states: Record<string, ModelState>, now: number) {
  const lines: Record<Exclude<Page, "now">, { long: string; short: string }> = {
    models: { long: "", short: "" }, jobs: { long: "", short: "" },
    devices: { long: "", short: "" }, programs: { long: "", short: "" },
  };
  if (a.models) {
    const n = a.models.length;
    const base = n === 0 ? "Nothing in memory" : `${n} in memory`;
    const busy = answering(a.models, states, now);
    lines.models = { long: busy ? `${base}, ${busy} answering` : base, short: base };
  }
  if (a.scheduler) {
    const text = a.scheduler.active ? `${a.scheduler.active} running` : "Nothing running";
    lines.jobs = { long: text, short: text };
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
  }
  const top = [...(a.data?.processes ?? [])].sort((x, y) => y.rss_mb - x.rss_mb)[0];
  if (top) lines.programs = { long: `${top.name} uses the most memory`, short: top.name };
  return lines;
}
