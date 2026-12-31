import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { StoreApp } from "./index";

const base = { version: "1", installed: false, compat: "green" as const };
const APPS = [
  { ...base, id: "playwright-mcp", name: "Playwright MCP", type: "plugin", category: "mcp", description: "Browser automation for agents" },
  { ...base, id: "mcpo", name: "MCPO", type: "plugin", description: "MCP-to-OpenAPI proxy" },
];
const TARGETS = [{ name: "local", label: "Controller", type: "local", tier_id: "t" }];
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

let calls: Array<{ url: string; method: string; body: any }> = [];

beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url);
    calls.push({ url: u, method: init?.method ?? "GET", body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
    if (u === "/api/store/catalog") return json(APPS);
    if (u === "/api/cluster/install-targets") return json(TARGETS);
    if (u === "/api/store/installed-v2") return json({ installed: [] });
    if (u === "/api/agents" || u === "/api/themes") return json([]);
    if (u === "/api/store/install-v2") return json({ status: "installed" });
    return new Response(null, { status: 404 });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.localStorage.clear(); });

const posts = (url: string) => calls.filter((c) => c.url === url && c.method === "POST");
const sections = () => within(screen.getByRole("navigation", { name: "Store sections" }));
async function open(section: string) {
  render(<StoreApp windowId="t" />);
  await screen.findByRole("navigation", { name: "Store sections" });
  await waitFor(() => expect(screen.queryByRole("status", { name: "Loading the Store" })).toBeNull());
  fireEvent.click(sections().getByRole("button", { name: section }));
}
const search = () => screen.getByRole("searchbox", { name: "Search the Store" });

describe("tool servers use category mcp", () => {
  it("playwright-mcp stands under Tool servers and not Plugins", async () => {
    await open("Tool servers");
    expect(screen.getByRole("button", { name: "Playwright MCP" })).toBeInTheDocument();
    fireEvent.click(sections().getByRole("button", { name: "Plugins" }));
    expect(screen.queryByRole("button", { name: "Playwright MCP" })).toBeNull();
  });

  it("mcpo stands under Plugins", async () => {
    await open("Plugins");
    expect(screen.getByRole("button", { name: "MCPO" })).toBeInTheDocument();
    fireEvent.click(sections().getByRole("button", { name: "Tool servers" }));
    expect(screen.queryByRole("button", { name: "MCPO" })).toBeNull();
  });

  it("sidebar counts fit", async () => {
    await open("Discover");
    const mcpBtn = sections().getByRole("button", { name: "Tool servers" });
    expect(mcpBtn).toHaveAttribute("aria-description", "1 items");
    const plugBtn = sections().getByRole("button", { name: "Plugins" });
    expect(plugBtn).toHaveAttribute("aria-description", "1 items");
  });

  it("search finds it", async () => {
    await open("Discover");
    fireEvent.change(search(), { target: { value: "playwright" } });
    expect(screen.getByRole("button", { name: "Playwright MCP" })).toBeInTheDocument();
  });

  it("Discover's shelf shows both kinds and All MCP servers opens the page", async () => {
    await open("Discover");
    fireEvent.click(screen.getByRole("button", { name: "All MCP servers" }));
    expect(screen.getByRole("button", { name: "Playwright MCP" })).toBeInTheDocument();
    fireEvent.click(sections().getByRole("button", { name: "Discover" }));
    fireEvent.click(screen.getByRole("button", { name: "All plugins" }));
    expect(screen.getByRole("button", { name: "MCPO" })).toBeInTheDocument();
  });

  it("pressing Get sends the same request body as before", async () => {
    await open("Tool servers");
    fireEvent.click(screen.getByRole("button", { name: "Install Playwright MCP" }));
    await waitFor(() => expect(posts("/api/store/install-v2")).toHaveLength(1));
    expect(posts("/api/store/install-v2")[0]!.body).toEqual({ app_id: "playwright-mcp", target_remote: "local" });
  });
});
