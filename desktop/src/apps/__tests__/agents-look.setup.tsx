import { vi } from "vitest";

/** One fake server for the look tests of the Agents app. */
export const json = (body: unknown, ok = true, status = 200) =>
  Promise.resolve({
    ok,
    status,
    headers: { get: () => "application/json" },
    json: () => Promise.resolve(body),
  } as unknown as Response);

export function agent(name: string, extra: Record<string, unknown> = {}) {
  return {
    name, display_name: name, host: "garden-pc", color: "#3b82f6", status: "running",
    vectors: 7, framework: "hermes", model: "small-model", paused: false, ...extra,
  };
}

export function serve(
  agents: unknown[],
  { archived = [] as unknown[], write = () => json({ success: true }), admin = false } = {},
) {
  const mock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    if (init?.method && init.method !== "GET") return write();
    if (url === "/api/agents?include_guests=1") return json(agents);
    if (url === "/api/agents/archived") return json(archived);
    if (url === "/auth/status") return json({ user: { is_admin: admin, id: "u1" } });
    if (url.startsWith("/api/agents/containers")) return json([]);
    return json({}, false, 404);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}
