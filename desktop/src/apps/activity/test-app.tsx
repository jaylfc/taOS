import { act, render, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import { ActivityApp } from "../ActivityApp";

// Shared by the Activity tests: a controller that answers from a table.

export const activity = (over: Record<string, unknown> = {}) => ({
  timestamp: 1,
  hardware: { board: "Test Board", cpu: { arch: "x86_64" }, ram_mb: 32768 },
  cpu: { cores: [{ core: 0, load_percent: 38, freq_khz: 2400000 }, { core: 1, load_percent: 22 }], overall_percent: 34 },
  memory: { total_mb: 32768, used_mb: 20275, available_mb: 1, percent: 62, swap_total_mb: 0, swap_used_mb: 0, swap_percent: 0 },
  npu: { cores: [], freq_hz: null, type: "none" },
  gpu: { load: null, vram_percent: null, vram_used_mb: null, vram_total_mb: null, type: "none" },
  gpus: [], thermal: [{ name: "cpu-thermal", temp_c: 48 }, { name: "nvme", temp_c: 72 }], zram: [],
  disk: { io_rate: { read_bps: 0, write_bps: 0 }, usage_percent: 41, total_gb: 2000, used_gb: 800 },
  network: [{ name: "eth0", rx_bps: 1_200_000, tx_bps: 87_500, rx_total: 1, tx_total: 1 }],
  processes: [{ pid: 7, name: "ollama", user: "taos", rss_mb: 2048, cpu_percent: 12 }],
  ...over,
});

const BASE: Record<string, unknown> = {
  "/api/activity": activity(),
  "/api/models/loaded": { loaded: [{ name: "qwen", backend: "ollama", purpose: "chat", ram_mb: 1024 }] },
  "/api/scheduler/stats": { submitted: 4, completed: 3, errors: 0, rejected: 0, active: 1, resources: [] },
  "/api/scheduler/tasks?limit=8": { tasks: [{ task_id: "t1", capability: "image-generation", submitter: "alex", resource: "gpu0", status: "running", elapsed_seconds: 5, started_at: null, completed_at: null }] },
  "/api/cluster/workers": [],
  "/api/activity/models?limit=200": { events: [], count: 0, event_types: [] },
};

/** An answer that arrives cut off: a good status, no readable JSON. */
export const BROKEN = new Error("cut off");

/** No answer at all, and an answer whose body never ends. A real fetch gives
 *  both up when it is aborted, and so do these. */
export const NEVER = Symbol("never");
export const NEVER_BODY = Symbol("never a body");
const hang = (signal?: AbortSignal | null) =>
  new Promise<never>((_, reject) => signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))));

export function stub(over: Record<string, unknown> = {}) {
  const table: Record<string, unknown> = { ...BASE, ...over };
  const mock = vi.fn(async (url: string, init?: RequestInit) => {
    const body = table[url];
    if (body === NEVER) return hang(init?.signal);
    if (body === NEVER_BODY) return { ok: true, status: 200, json: () => hang(init?.signal) };
    if (body === BROKEN) return { ok: true, status: 200, json: async () => { throw new SyntaxError("cut off"); } };
    if (body instanceof Error) throw body;
    if (typeof body === "number") return { ok: false, status: body, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => body ?? {} };
  });
  vi.stubGlobal("fetch", mock);
  return { mock, table, count: (url: string) => mock.mock.calls.filter((c) => c[0] === url).length };
}

export const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

export async function open(over: Record<string, unknown> = {}) {
  const s = stub(over);
  const view = render(<ActivityApp windowId="w" />);
  await flush();
  return { ...s, ...view };
}

export const section = (name: string) =>
  within(screen.getByRole("navigation", { name: "Activity sections" })).getByRole("button", { name: new RegExp(`^${name}`) });
