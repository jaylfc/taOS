import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const openWindow = vi.hoisted(() => vi.fn());
const addNotification = vi.hoisted(() => vi.fn());
const sse = vi.hoisted(() => ({ urls: [] as string[], message: null as null | ((e: { data: string }) => void), open: undefined as undefined | (() => void), closed: 0 }));
const mobile = vi.hoisted(() => ({ on: false }));
vi.mock("@/stores/process-store", () => ({ useProcessStore: (sel: (s: object) => unknown) => sel({ openWindow }) }));
vi.mock("@/stores/notification-store", () => ({ useNotificationStore: (sel: (s: object) => unknown) => sel({ addNotification }) }));
vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => mobile.on }));
vi.mock("@/lib/clipboard", () => ({ copyText: async () => true }));
vi.mock("@/lib/sse", () => ({
  createSseConnection: (o: { url: string; onOpen: () => void; onMessage: (e: { data: string }) => void }) => {
    sse.urls.push(o.url);
    sse.message = o.onMessage;
    sse.open = o.onOpen;
    o.onOpen();
    return () => { sse.closed += 1; };
  },
}));

import { MCPApp } from "../MCPApp";

/** Rows as tinyagentos/routes/mcp.py sends them: `running`, no status word. */
const row = (id: string, over: object = {}) => ({
  id, name: id, description: "", version: "1.2.3", installed_at: 1_700_000_000, config: {}, transport: "stdio", running: false, pid: null,
  last_started_at: null, last_exit_code: null, last_error: null, uptime_s: null, log_count: 0, ...over,
});
const access = (id: number, scope_kind: string, scope_id: string | null, tools: string[] = [], resources: string[] = []) => ({
  id, server_id: "fetch", scope_kind, scope_id, allowed_tools: tools, allowed_resources: resources, created_at: 1,
});

const start = () => ({
  servers: [
    row("fetch", { name: "Fetch", description: "Reads web pages", running: true, pid: 42, last_started_at: 1_700_000_000 }),
    row("broken", { name: "Broken", last_exit_code: 1 }),
    row("quiet", { name: "Quiet", last_exit_code: -15 }),
  ],
  access: [access(7, "agent", "ada", ["read_page"], ["/data/*"])],
  tools: [] as unknown[],
  env: ["API_KEY"],
  config: { cmd: ["fetch"], env: { MODE: "[redacted]" } } as object,
  fail: {} as Record<string, number>,
});
let world = start();
let sent: { method: string; url: string; body: unknown }[] = [];

function answer(url: string, init?: RequestInit) {
  const method = init?.method ?? "GET";
  if (method !== "GET") sent.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
  const status = world.fail[`${method} ${url}`];
  const reply = (body: unknown) => Promise.resolve({ ok: !status, status: status ?? 200, json: () => Promise.resolve(body) });
  if (status) return reply({ error: "x" });
  if (url === "/api/mcp/servers") return reply({ servers: world.servers });
  if (url === "/api/agents") return reply([{ name: "ada", display_name: "Ada" }, { name: "bob" }]);
  if (url === "/api/relationships/groups") return reply([{ id: 3, name: "writers", members: [] }]);
  const rest = url.replace(/^\/api\/mcp\/servers\/[^/]+/, "");
  if (method === "DELETE" && rest === "") return reply({ ok: true, agents_affected: ["ada"], env_secrets_dropped: 2 });
  if (rest === "/permissions") return reply(method === "GET" ? { server_id: "fetch", attachments: world.access } : { ok: true, attachment_id: 9 });
  if (rest === "/capabilities") return reply({ server_id: "fetch", capabilities: world.tools });
  if (rest === "/env") return reply(method === "GET" ? { server_id: "fetch", env_keys: world.env } : { ok: true });
  if (rest === "/config") return reply(method === "GET" ? { server_id: "fetch", config: world.config } : { ok: true });
  if (rest === "/used-by") return reply({ server_id: "fetch", agents: [{ scope_kind: "all", scope_id: null }, { scope_kind: "agent", scope_id: "ada" }] });
  if (rest.startsWith("/logs?")) return reply({ logs: [{ idx: 0, ts: 10, level: "info", stream: "stdout", line: "earlier line" }], count: 1 });
  return reply({ ok: true });
}

async function openServer(name = "Fetch", tab?: string) {
  render(<MCPApp windowId="w" />);
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${name}, `) }));
  if (tab) fireEvent.click(await screen.findByRole("tab", { name: tab }));
}

beforeEach(() => {
  world = start();
  sent = [];
  mobile.on = false;
  Object.assign(sse, { urls: [], message: null, closed: 0 });
  vi.stubGlobal("fetch", vi.fn(answer));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("MCP servers: the list", () => {
  it("shows every installed server with the state the controller tells", async () => {
    render(<MCPApp windowId="w" />);
    expect(await screen.findByRole("button", { name: "Fetch, Running" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Broken, Failed" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Quiet, Stopped" })).toBeTruthy();
  });

  it("says when nothing is installed and leads to the Store", async () => {
    world.servers = [];
    render(<MCPApp windowId="w" />);
    expect(await screen.findByText("No MCP servers installed")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: /Browse MCP servers in Store/ })[0]!);
    expect(openWindow).toHaveBeenCalledWith("store", expect.anything());
  });

  it("says when the list cannot be loaded and tries again", async () => {
    world.fail["GET /api/mcp/servers"] = 500;
    render(<MCPApp windowId="w" />);
    expect((await screen.findByRole("alert")).textContent).toBe("Could not load MCP servers.");
    world.fail = {};
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: "Fetch, Running" })).toBeTruthy();
  });

  it("shows what a slow controller answers, though the next look has begun", async () => {
    vi.useFakeTimers();
    let slow = false;
    const base = vi.fn(answer);
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => (
      slow ? new Promise((resolve) => setTimeout(() => resolve(base(url, init)), 45_000)) : base(url, init)
    )));
    render(<MCPApp windowId="w" />);
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
    expect(screen.getByRole("button", { name: "Fetch, Running" })).toBeTruthy();
    slow = true;
    world.servers[0] = row("fetch", { name: "Fetch", last_exit_code: 1 });
    await act(async () => { await vi.advanceTimersByTimeAsync(120_000); });
    expect(screen.getByRole("button", { name: "Fetch, Failed" })).toBeTruthy();
  });

  it("notices by itself that a server stopped", async () => {
    vi.useFakeTimers();
    render(<MCPApp windowId="w" />);
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
    world.servers[0] = row("fetch", { name: "Fetch", last_exit_code: 1 });
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(screen.getByRole("button", { name: "Fetch, Failed" })).toBeTruthy();
  });

  it("disables all action controls while one action is running", async () => {
    let finish!: () => void;
    const wait = new Promise<void>((r) => { finish = r; });
    const base = vi.fn(answer);
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (method === "POST" && String(url).endsWith("/fetch/stop")) return wait.then(() => base(url, init));
      return base(url, init);
    }));
    render(<MCPApp windowId="w" />);
    fireEvent.click(await screen.findByRole("button", { name: "Fetch, Running" }));
    fireEvent.click(await screen.findByRole("button", { name: "Stop server" }));
    fireEvent.click(screen.getByRole("button", { name: "Quiet, Stopped" }));
    const startBtn = await screen.findByRole("button", { name: "Start server" });
    expect((startBtn as HTMLButtonElement).disabled).toBe(true);
    finish();
    await waitFor(() => expect((screen.getByRole("button", { name: "Start server" }) as HTMLButtonElement).disabled).toBe(false));
  });

  it("starts a server from its menu and names what went wrong", async () => {
    world.fail["POST /api/mcp/servers/quiet/start"] = 403;
    render(<MCPApp windowId="w" />);
    fireEvent.contextMenu(await screen.findByRole("button", { name: "Quiet, Stopped" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Start" }));
    await waitFor(() => expect(addNotification).toHaveBeenCalledWith(expect.objectContaining({
      title: "Quiet", body: "Could not start the server. Only an administrator can do this.",
    })));
  });

  it("is list, then page, then back on a phone", async () => {
    mobile.on = true;
    await openServer();
    expect(await screen.findByText("Reads web pages")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Quiet, Stopped" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Back to MCP servers" }));
    expect(screen.getByRole("button", { name: "Quiet, Stopped" })).toBeTruthy();
  });
});

describe("MCP servers: access", () => {
  it("lists who has access and takes it away", async () => {
    await openServer("Fetch", "Permissions");
    expect(await screen.findByText("Agent: ada")).toBeTruthy();
    expect(screen.getByText("read_page")).toBeTruthy();
    expect(screen.getByText("/data/*")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove access of Agent: ada" }));
    await waitFor(() => expect(sent).toContainEqual({ method: "DELETE", url: "/api/mcp/servers/fetch/permissions/7", body: undefined }));
  });

  it("never says that nobody has access when it could not ask", async () => {
    world.fail["GET /api/mcp/servers/fetch/permissions"] = 500;
    await openServer("Fetch", "Permissions");
    expect((await screen.findByRole("alert")).textContent).toBe("Could not load who has access.");
    expect(screen.queryByText("No agent may use this server yet")).toBeNull();
  });

  const dialog = async () => {
    await openServer("Fetch", "Permissions");
    fireEvent.click(await screen.findByRole("button", { name: "Give access" }));
    return within(await screen.findByRole("dialog", { name: "Give access" }));
  };

  it("shows an error and retry when a recipient list fails to load", async () => {
    world.fail["GET /api/relationships/groups"] = 500;
    const d = await dialog();
    fireEvent.click(d.getByRole("button", { name: "One group" }));
    expect((await d.findByRole("alert")).textContent).toBe("Could not load the groups.");
    expect(d.queryByText("Loading...")).toBeNull();
    world.fail = {};
    fireEvent.click(d.getByRole("button", { name: "Try again" }));
    expect(await d.findByRole("button", { name: "writers" })).toBeTruthy();
  });

  it("gives a group access under its name, with the limits typed", async () => {
    const d = await dialog();
    fireEvent.click(d.getByRole("button", { name: "One group" }));
    fireEvent.click(await d.findByRole("button", { name: "writers" }));
    fireEvent.click(d.getByRole("switch", { name: "Allow all tools" }));
    fireEvent.change(d.getByLabelText("Tool names"), { target: { value: "read_page\nfind" } });
    fireEvent.click(d.getByRole("button", { name: "Add limit" }));
    fireEvent.change(d.getByLabelText("Resource limit 1"), { target: { value: "/data/*" } });
    expect(d.getByText("writers may use only read_page, find, with only the resources /data/*.")).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Give access" }));
    await waitFor(() => expect(sent).toEqual([{ method: "POST", url: "/api/mcp/servers/fetch/permissions",
      body: { scope_kind: "group", scope_id: "writers", allowed_tools: ["read_page", "find"], allowed_resources: ["/data/*"] } }]));
  });

  it("does not turn 'no tool chosen' into 'every tool'", async () => {
    world.tools = ["read_page"];
    const d = await dialog();
    fireEvent.click(await d.findByRole("button", { name: "bob" }));
    fireEvent.click(d.getByRole("switch", { name: "Allow all tools" }));
    fireEvent.click(d.getByRole("button", { name: "Give access" }));
    expect(d.getByRole("alert").textContent).toBe("Name at least one tool, or allow all tools.");
    expect(sent).toEqual([]);
    fireEvent.click(d.getByRole("checkbox", { name: "read_page" }));
    fireEvent.click(d.getByRole("button", { name: "Give access" }));
    await waitFor(() => expect(sent[0]?.body).toMatchObject({ scope_kind: "agent", scope_id: "bob", allowed_tools: ["read_page"] }));
  });

  it("says when somebody has access already", async () => {
    const d = await dialog();
    fireEvent.click(await d.findByRole("button", { name: "Ada" }));
    fireEvent.click(d.getByRole("button", { name: "Give access" }));
    expect(d.getByRole("alert").textContent).toBe("Ada has access already. Remove that entry first to change it.");
    expect(sent).toEqual([]);
  });

  it("does not claim there is no access when only a group grant exists", async () => {
    // /used-by returns empty because it excludes group attachments
    const base = vi.fn(answer);
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      if (String(url).endsWith("/used-by")) return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ server_id: "fetch", agents: [] }) });
      return base(url, init);
    }));
    await openServer("Fetch", "Used by");
    expect(await screen.findByText("No agent has access of its own")).toBeTruthy();
  });

  it("shows the agents that may use the server", async () => {
    await openServer("Fetch", "Used by");
    expect(await screen.findByText("All agents")).toBeTruthy();
    expect(screen.getByText("Agent: ada")).toBeTruthy();
  });
});

describe("MCP servers: values, configuration, log", () => {
  it("keeps edits made while an environment save is pending", async () => {
    let finish!: () => void;
    const wait = new Promise<void>((r) => { finish = r; });
    const base = vi.fn(answer);
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (method === "PUT" && String(url).endsWith("/env")) return wait.then(() => base(url, init));
      return base(url, init);
    }));
    await openServer("Fetch", "Env");
    const value = await screen.findByLabelText("Value of API_KEY") as HTMLInputElement;
    fireEvent.change(value, { target: { value: "first" } });
    fireEvent.click(screen.getByRole("button", { name: "Save environment values" }));
    // inputs must be locked while save is in flight so pending edits can't be lost on reload
    expect((screen.getByLabelText("Value of API_KEY") as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Add variable" }) as HTMLButtonElement).disabled).toBe(true);
    finish();
    await waitFor(() => expect((screen.getByLabelText("Value of API_KEY") as HTMLInputElement).disabled).toBe(false));
    expect(sent).toEqual([{ method: "PUT", url: "/api/mcp/servers/fetch/env", body: { env: { API_KEY: "first" } } }]);
    expect((screen.getByLabelText("Value of API_KEY") as HTMLInputElement).value).toBe("");
  });

  it("shows the names of saved values and sends only what was typed", async () => {
    world.env = ["API_KEY", "OTHER"];
    await openServer("Fetch", "Env");
    expect(((await screen.findByLabelText("Name of API_KEY")) as HTMLInputElement).value).toBe("API_KEY");
    fireEvent.change(screen.getByLabelText("Value of API_KEY"), { target: { value: "new" } });
    fireEvent.click(screen.getByRole("button", { name: "Add variable" }));
    fireEvent.change(screen.getByLabelText("Name of the new variable"), { target: { value: "MODE" } });
    fireEvent.change(screen.getByLabelText("Value of MODE"), { target: { value: "fast" } });
    fireEvent.click(screen.getByRole("button", { name: "Save environment values" }));
    await waitFor(() => expect(sent).toEqual([{ method: "PUT", url: "/api/mcp/servers/fetch/env", body: { env: { API_KEY: "new", MODE: "fast" } } }]));
    expect((await screen.findByRole("status")).textContent).toContain("Saved.");
  });

  it("does not duplicate a newly saved variable after reload", async () => {
    world.env = ["API_KEY"];
    const base = vi.fn(answer);
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (method === "PUT" && String(url).endsWith("/env")) {
        const body = JSON.parse(String(init?.body));
        world.env = [...new Set([...world.env, ...Object.keys(body.env as Record<string, string>)])];
      }
      return base(url, init);
    }));
    await openServer("Fetch", "Env");
    await screen.findByLabelText("Value of API_KEY");
    fireEvent.click(screen.getByRole("button", { name: "Add variable" }));
    fireEvent.change(screen.getByLabelText("Name of the new variable"), { target: { value: "MODE" } });
    fireEvent.change(screen.getByLabelText("Value of MODE"), { target: { value: "fast" } });
    fireEvent.click(screen.getByRole("button", { name: "Save environment values" }));
    await waitFor(() => expect(screen.getByRole("status")).toBeTruthy());
    expect(screen.getAllByLabelText(/^Value of /)).toHaveLength(2);
    expect(screen.getByLabelText("Value of MODE")).toBeTruthy();
  });

  it("does not show success when the configuration changed while saving", async () => {
    let finish!: () => void;
    const wait = new Promise<void>((r) => { finish = r; });
    const base = vi.fn(answer);
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (method === "PUT" && String(url).endsWith("/config")) return wait.then(() => base(url, init));
      return base(url, init);
    }));
    await openServer("Fetch", "Config");
    const field = (await screen.findByLabelText("Server configuration JSON")) as HTMLTextAreaElement;
    fireEvent.click(screen.getByRole("button", { name: "Save configuration" }));
    fireEvent.change(field, { target: { value: '{"cmd":["newer"]}' } });
    finish();
    await waitFor(() => expect((screen.getByRole("button", { name: "Save configuration" }) as HTMLButtonElement).disabled).toBe(false));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("saves the configuration in the form the controller takes", async () => {
    await openServer("Fetch", "Config");
    const field = (await screen.findByLabelText("Server configuration JSON")) as HTMLTextAreaElement;
    expect(JSON.parse(field.value)).toEqual(world.config);
    fireEvent.change(field, { target: { value: "[1]" } });
    expect((screen.getByRole("button", { name: "Save configuration" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(field, { target: { value: '{"cmd":["other"]}' } });
    fireEvent.click(screen.getByRole("button", { name: "Save configuration" }));
    await waitFor(() => expect(sent).toEqual([{ method: "PUT", url: "/api/mcp/servers/fetch/config", body: { config: { cmd: ["other"] } } }]));
  });

  it.each([["Config", "/config", "Save configuration"], ["Env", "/env", "Save environment values"]])(
    "%s offers nothing to save when it could not be loaded", async (tab, path, save) => {
      world.fail[`GET /api/mcp/servers/fetch${path}`] = 403;
      await openServer("Fetch", tab);
      expect((await screen.findByRole("alert")).textContent).toContain("Only an administrator can do this.");
      expect(screen.queryByRole("button", { name: save })).toBeNull();
    });

  it("does not duplicate a line that arrives in history and then again in the stream", async () => {
    world = { ...start(), servers: [row("fetch", { name: "Fetch", running: true, pid: 1, last_started_at: 1_700_000_000 })] };
    await openServer("Fetch", "Logs");
    expect(await screen.findByText("earlier line")).toBeTruthy();
    act(() => sse.message?.({ data: JSON.stringify({ idx: 0, ts: 10, level: "info", stream: "stdout", line: "earlier line" }) }));
    expect(screen.getAllByText("earlier line")).toHaveLength(1);
  });

  it("keeps the lines still for a reader while the log is read again", async () => {
    await openServer("Fetch", "Logs");
    expect(await screen.findByText("earlier line")).toBeTruthy();
    const box = screen.getByRole("log");
    Object.defineProperties(box, { scrollHeight: { value: 1000, configurable: true }, clientHeight: { value: 200, configurable: true } });
    box.scrollTop = 100;
    fireEvent.scroll(box);
    const before = box.textContent;
    await act(async () => { sse.open?.(); });
    act(() => sse.message?.({ data: JSON.stringify({ idx: 50, ts: 50, level: "info", stream: "stdout", line: "newer line" }) }));
    expect(box.textContent).toBe(before);
    fireEvent.click(screen.getByRole("button", { name: "Newest" }));
    expect(screen.getByText("newer line")).toBeTruthy();
  });

  it("shows the lines of a restarted server, which count from 0 again", async () => {
    await openServer("Fetch", "Logs");
    expect(await screen.findByText("earlier line")).toBeTruthy();
    act(() => sse.message?.({ data: JSON.stringify({ idx: 0, ts: 99, level: "info", stream: "stdout", line: "hello again" }) }));
    expect(screen.getByRole("log").textContent).toBe("earlier linehello again");
  });

  it("shows the earlier log, then each new line once, and leaves a reader in place", async () => {
    await openServer("Fetch", "Logs");
    expect(await screen.findByText("earlier line")).toBeTruthy();
    act(() => sse.message?.({ data: JSON.stringify({ idx: 1, ts: 11, level: "error", stream: "stderr", line: "it broke" }) }));
    expect(screen.getByText("it broke").className).toContain("danger");
    const box = screen.getByRole("log");
    Object.defineProperties(box, { scrollHeight: { value: 1000 }, clientHeight: { value: 200 } });
    box.scrollTop = 100;
    fireEvent.scroll(box);
    act(() => sse.message?.({ data: JSON.stringify({ ts: 12, level: "info", line: "more" }) }));
    expect(box.scrollTop).toBe(100);
    fireEvent.click(screen.getByRole("button", { name: "Newest" }));
    expect(box.scrollTop).toBe(1000);
  });

  it("does not wait for the log of a server that is not running", async () => {
    await openServer("Quiet", "Logs");
    expect(screen.getByText(/The server is not running/)).toBeTruthy();
    expect(sse.urls).toEqual([]);
  });
});

describe("MCP servers: uninstall", () => {
  it("names who loses access and removes the server", async () => {
    await openServer();
    await screen.findByText("1 entry");
    fireEvent.click(screen.getByRole("button", { name: "Uninstall Fetch" }));
    const d = within(screen.getByRole("dialog", { name: "Uninstall Fetch?" }));
    expect(d.getByText("These lose their access: Agent: ada.")).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Uninstall" }));
    await waitFor(() => expect(addNotification).toHaveBeenCalledWith(expect.objectContaining({
      title: "Removed Fetch", body: "1 agent lost access. 2 saved secrets deleted.",
    })));
  });

  it("wants the name typed when three or more have access", async () => {
    world.access = [access(1, "agent", "ada"), access(2, "agent", "bob"), access(3, "group", "writers")];
    await openServer();
    await screen.findByText("3 entries");
    fireEvent.click(screen.getByRole("button", { name: "Uninstall Fetch" }));
    const d = within(screen.getByRole("dialog"));
    const go = d.getByRole("button", { name: "Uninstall" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(d.getByRole("textbox"), { target: { value: "fetch" } });
    expect(go.disabled).toBe(false);
  });
});
