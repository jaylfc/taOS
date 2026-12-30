import { act, render } from "@testing-library/react";
import { vi } from "vitest";
import { ProjectsApp } from "../index";

// Shared by the new-look tests: a controller that answers from a table.

const project = (id: string, name: string, description = "") => ({
  id, name, slug: id, description, status: "active", created_by: "u1", created_at: 0, updated_at: 0,
});

export const card = (id: string, title: string, over: Record<string, unknown> = {}) => ({
  id, project_id: "bakery", parent_task_id: null, title, body: "", status: "open", priority: 2,
  labels: [], assignee_id: null, claimed_by: null, claimed_at: null, closed_at: null, closed_by: null,
  element_id: null, created_by: "u1", created_at: 1, updated_at: 1, ...over,
});

export type Answer = unknown | ((init?: RequestInit) => unknown);
export const fail = (status: number) => new Response("{}", { status });

const BASE: Record<string, Answer> = {
  "/auth/me": { user: { id: "u1", username: "alex", full_name: "Alex" } },
  "/api/projects?status=active": { items: [project("bakery", "Harbour Bakery", "Bread and cakes"), project("portugal", "Portugal in June")] },
  "/api/projects/bakery/members": { items: [
    { project_id: "bakery", member_id: "baker", member_kind: "native", role: "member", memory_seed: "none", added_at: 0 },
  ] },
  "/api/agents": [{ id: "baker", name: "baker", display_name: "Baker" }],
  "/api/agents/registry": [],
  "/api/projects/bakery/elements": { items: [] },
  "/api/projects/bakery/tasks": { items: [card("t1", "Photos of the new bread"), card("t2", "New price list", { status: "claimed", claimed_by: "baker", status_note: "Waiting for the flour price" }), card("t3", "Ten test orders", { status: "closed" })] },
  "/api/projects/bakery/tasks?status=open": { items: [card("t1", "Photos of the new bread")] },
  "/api/projects/bakery/tasks?status=claimed": { items: [card("t2", "New price list", { status: "claimed", claimed_by: "baker", status_note: "Waiting for the flour price" })] },
  "/api/projects/bakery/tasks?status=closed": { items: [card("t3", "Ten test orders", { status: "closed" })] },
  "/api/projects/bakery/tasks?status=quarantined": { items: [] },
  "/api/projects/bakery/tasks?status=parked": { items: [] },
  "/api/projects/bakery/tasks/t1/comments": { items: [] },
  "/api/projects/bakery/tasks/t1/relationships?direction=from": { items: [] },
  "/api/projects/bakery/tasks/t1/relationships?direction=to": { items: [] },
  "/api/projects/bakery/files": [{ name: "Price list.pdf", path: "Price list.pdf", is_dir: false, size: 10, modified: 100 }],
  "/api/decisions?status=pending&limit=500": { items: [{ id: "d1", project_id: "bakery", from_agent: "baker", question: "Take orders from Monday?", status: "pending", options: [], created_at: 1 }] },
};

/** The live streams the app opened, to send it an event. */
export const streams: { onmessage: ((e: { data: string }) => void) | null }[] = [];
export function stub(over: Record<string, Answer> = {}) {
  const table: Record<string, Answer> = { ...BASE, ...over };
  const calls: { url: string; method: string }[] = [];
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push({ url, method });
    const key = method === "GET" ? url : `${method} ${url}`;
    let body = table[key];
    if (typeof body === "function") body = (body as (i?: RequestInit) => unknown)(init);
    if (body instanceof Response) return body.clone();
    if (body === undefined) return new Response("{}", { status: 404 });
    return new Response(JSON.stringify(body), { status: 200 });
  });
  vi.stubGlobal("fetch", mock);
  streams.length = 0;
  vi.stubGlobal("EventSource", class {
    onmessage: ((e: { data: string }) => void) | null = null;
    constructor() { streams.push(this); }
    close() {}
  });
  return { table, calls };
}

export const flush = () => act(async () => { for (let i = 0; i < 4; i++) await new Promise((r) => setTimeout(r, 0)); });

export async function open(over: Record<string, Answer> = {}, props: Record<string, string> = {}) {
  localStorage.clear();
  window.history.replaceState(null, "", "/");
  const s = stub(over);
  const view = render(<ProjectsApp windowId="w" {...props} />);
  await flush();
  return { ...s, ...view };
}
