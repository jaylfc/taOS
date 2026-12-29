import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import { MemoryApp } from "../MemoryApp";
import { useSorting } from "./sort-store";

// Shared by the Memory tests: a controller that answers from a table. Every
// conversation here is made up.

export const DAY = new Date().toISOString().slice(0, 10);

export const user = (over: Record<string, unknown> = {}) => ({
  authenticated: true, user: { id: "1", username: "alex", is_admin: true, ...over },
});

export const SESSION = {
  id: 7, date: DAY, topic: "Backup plan for the studio", description: "Where the second copies go.",
  category: "planning", start_str: "09:05", end_str: "09:47", duration_str: "42min",
};

export const line = (agent: string, content: string, at = 1798535100) =>
  JSON.stringify({ timestamp: at, event_type: "conversation", agent_name: agent, data: { content } });

const BASE: Record<string, unknown> = {
  "/auth/status": user(),
  "/api/memory/backend/capabilities": { name: "taosmd", version: "0.4.0", capabilities: ["catalog", "pipeline"] },
  "/api/memory/stats": { kg: { entities: 184, triples: 612 }, archive: { total_events: 12480, disk_usage_mb: 46.2 }, vector: {}, crystals: {} },
  "/api/memory/catalog/stats": { total_sessions: 326, days_cataloged: 92, last_split_date: DAY },
  "/api/settings/memory-url": { url: "http://localhost:7900", is_local: true, reachable: true, tier: "gpu-8gb" },
  "/api/memory/model": { model: null, supported: true },
  "/api/agents": [{ name: "mira", display_name: "Mira", memory_mode: "shared" }, { name: "pip" }],
  "/api/agents/mira/memory-config": { strategy: "fast", layers: ["archive"], extra: 1 },
  "/api/agents/pip/memory-config": {},
  "/api/memory/backend/settings-schema": {
    properties: {
      default_strategy: { type: "string", enum: ["thorough", "fast"], description: "Default strategy." },
      retention_hot_threshold: { type: "number", minimum: 0, maximum: 1 },
      processing_schedule: { type: "string" },
      crystallize_enabled: { type: "boolean" },
      api_token: { type: "string" },
    },
  },
  "/api/memory/settings": { default_strategy: "thorough", retention_hot_threshold: 0.8, processing_schedule: "0 2 * * *", crystallize_enabled: true, api_token: "stored-value" },
  "/api/providers": [{ name: "local", models: [{ id: "qwen3:4b" }, { name: "phi4" }] }],
  [`/api/memory/catalog/date/${DAY}`]: [SESSION],
  "/api/memory/catalog/session/7/context": { ...SESSION, archive_lines: [line("", "Where should the copy live?"), line("mira", "On the office machine.")] },
};

type Answer = unknown | ((init?: RequestInit) => unknown);

/** A number is that status; an Error is nothing answering; a promise is awaited.
 *  Keys may name the method: "PUT /api/memory/settings". */
export function stub(over: Record<string, Answer> = {}) {
  const table: Record<string, Answer> = { ...BASE, ...over };
  const mock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    let body = table[`${method} ${url}`] ?? table[url];
    if (typeof body === "function") body = (body as (i?: RequestInit) => unknown)(init);
    body = await body;
    if (body instanceof Error) throw new TypeError(body.message);
    if (typeof body === "number") return { ok: false, status: body, json: async () => ({ error: "server words" }) };
    return { ok: body !== undefined, status: body === undefined ? 404 : 200, json: async () => body };
  });
  vi.stubGlobal("fetch", mock);
  return {
    mock, table,
    count: (url: string) => mock.mock.calls.filter((c) => c[0] === url).length,
    sent: (method: string) => mock.mock.calls.filter((c) => c[1]?.method === method)
      .map((c) => [c[0], c[1]?.body ? JSON.parse(String(c[1].body)) : null]),
  };
}

export function later<T = unknown>() {
  let done!: (v: T) => void;
  const promise = new Promise<T>((r) => { done = r; });
  return { promise, done };
}

export const flush = () => act(async () => { for (let i = 0; i < 4; i++) await new Promise((r) => setTimeout(r, 0)); });

export async function open(over: Record<string, Answer> = {}, props: { page?: string } = {}) {
  useSorting.setState({ owner: "", runs: [], running: false, finished: 0 });
  const s = stub(over);
  const view = render(<MemoryApp windowId="w" {...props} />);
  await flush();
  return { ...s, ...view };
}

export const nav = () => within(screen.getByRole("navigation", { name: "Memory sections" }));

export async function press(el: HTMLElement) {
  fireEvent.click(el);
  await flush();
}

export const button = (name: string | RegExp) => screen.getByRole("button", { name });

export async function go(section: string) {
  await press(nav().getByRole("button", { name: section }));
}
