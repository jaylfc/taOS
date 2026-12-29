import { vi } from "vitest";
import type { Provider } from "../types";

export function provider(over: Partial<Provider> & { name: string }): Provider {
  return {
    type: "openrouter",
    url: `https://${over.name.toLowerCase()}.invalid/v1`,
    priority: 10,
    status: "ok",
    response_ms: 5,
    models: [],
    category: "cloud",
    enabled: true,
    ...over,
  };
}

export function engine(over: Partial<Provider> & { name: string }): Provider {
  return provider({ type: "ollama", category: "local", auto_manage: true, keep_alive_minutes: 10, lifecycle_state: "stopped", ...over });
}

function reply(body: unknown, status = 200) {
  return {
    ok: status < 400,
    status,
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => body,
  };
}

export interface ServerState {
  providers: Provider[];
  downloads?: unknown[];
  refuse?: { path: RegExp; error: string };
}

/** A stand-in controller. Change `state` to change what the next request sees. */
export function fakeServer(state: ServerState) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url);
    const method = (init?.method ?? "GET").toUpperCase();
    if (method !== "GET" && state.refuse?.path.test(u)) return reply({ error: state.refuse.error }, 500);
    if (u === "/auth/me") return reply({ user: { is_admin: true } });
    if (u === "/api/providers/types") return reply({ cloud: ["openai", "openrouter"], local: ["ollama"] });
    if (u === "/api/providers" && method === "GET") return reply(state.providers);
    if (u === "/api/agents") return reply([]);
    if (u === "/api/cluster/workers") return reply({ workers: [] });
    if (u === "/api/models") {
      return reply({
        models: [{ id: "gemma", name: "Gemma", description: "Small", variants: [{ id: "q4", size_mb: 100 }] }],
        downloaded_files: [],
      });
    }
    if (u === "/api/models/downloads") return reply({ downloads: state.downloads ?? [] });
    if (u.startsWith("/api/models/downloads/")) return reply({ percent: 40, status: "downloading" });
    if (u === "/api/providers/test") return reply({ reachable: true, response_ms: 7 });
    return reply({});
  });
}

export function calls(fetchMock: ReturnType<typeof fakeServer>, method: string, path?: string) {
  return fetchMock.mock.calls.filter(
    ([u, init]) => (init?.method ?? "GET").toUpperCase() === method && (path === undefined || u === path),
  );
}
