import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { StoreApp } from "./index";
import { resolveSection } from "./sections";
import { sourceOf } from "./words";
import type { CatalogApp, InstallTarget } from "./types";

const APPS = [
  { id: "home-assistant", name: "Home Assistant", type: "service", category: "home", version: "1", description: "HA", installed: false },
  { id: "whisperx", name: "WhisperX", type: "service", category: "voice", version: "1", description: "WX", installed: false },
  { id: "gitea", name: "Gitea", type: "service", category: "dev-tool", version: "1", description: "Git", installed: false },
  { id: "odd", name: "Odd", type: "service", category: "never-heard-of", version: "1", description: "Something new", installed: false },
  { id: "tiny", name: "Tiny", type: "model", version: "1", description: "A small model", installed: false },
];
const TARGETS = [{ name: "local", label: "Controller", type: "local" }];
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const u = String(url);
    if (u === "/api/store/catalog") return json(APPS);
    if (u === "/api/cluster/install-targets") return json(TARGETS);
    if (u === "/api/store/installed-v2") return json({ installed: [] });
    if (u === "/api/agents" || u === "/api/themes") return json([]);
    return new Response(null, { status: 404 });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.localStorage.clear(); });

async function open(section?: string) {
  render(<StoreApp windowId="t" section={section} />);
  await screen.findByRole("navigation", { name: "Store sections" });
  await waitFor(() => expect(screen.queryByRole("status", { name: "Loading the Store" })).toBeNull());
  if (!section) fireEvent.click(within(screen.getByRole("navigation", { name: "Store sections" })).getByRole("button", { name: "Apps" }));
}
const row = (id: string) => within(screen.getByTestId(`store-row-${id}`));

describe("Apps categories for service apps", () => {
  it("puts Home Assistant under Home, WhisperX under Sound and video, Gitea under Tools", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Home" }));
    expect(screen.getByRole("button", { name: "Home Assistant" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "WhisperX" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "All" }));
    fireEvent.click(screen.getByRole("button", { name: "Sound and video" }));
    expect(screen.getByRole("button", { name: "WhisperX" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Gitea" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "All" }));
    fireEvent.click(screen.getByRole("button", { name: "Tools" }));
    expect(screen.getByRole("button", { name: "Gitea" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Home Assistant" })).toBeNull();
  });

  it("shows every category with its own heading, and an unknown one under Tools", async () => {
    await open();
    expect(within(screen.getByRole("region", { name: "Home" })).getByRole("heading", { name: "Home" })).toBeInTheDocument();
    const tools = within(screen.getByRole("region", { name: "Tools" }));
    expect(tools.getByRole("button", { name: "Gitea" })).toBeInTheDocument();
    expect(tools.getByRole("button", { name: "Odd" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Games" })).toBeNull();
  });
});

describe("The lines under a name", () => {
  it("keeps what the app does and says below it where it runs", async () => {
    await open();
    expect(row("gitea").getByText("Git")).toBeInTheDocument();
    expect(row("gitea").getByText("Runs on your controller")).toBeInTheDocument();
  });

  it("says nothing about the place for a model", async () => {
    await open("models");
    expect(row("tiny").getByText("A small model")).toBeInTheDocument();
    expect(row("tiny").queryByText(/Runs on/)).toBeNull();
  });

  it("does not say controller for an app that is, or goes, somewhere else", () => {
    const app = { ...APPS[2], installed: true } as unknown as CatalogApp;
    const here = { name: "local", label: "Controller", type: "local" } as InstallTarget;
    const other = { name: "box", label: "Box", type: "remote" } as InstallTarget;
    expect(sourceOf(app, here, "127.0.0.1")).toBe("Runs on your controller");
    expect(sourceOf(app, other, "[::1]")).toBe("Runs on your controller");
    expect(sourceOf(app, here, "192.0.2.4")).toBe("");
    expect(sourceOf({ ...app, installed: false }, other, null)).toBe("");
    expect(sourceOf({ ...app, installed: false }, undefined, undefined)).toBe("Runs on your controller");
  });
});

describe("Sections", () => {
  it("stands Studios, Plugins and Themes under taOS, Installed and Updates under Yours", async () => {
    await open();
    const nav = screen.getByRole("navigation", { name: "Store sections" });
    const words = [...nav.querySelectorAll("h3, button")].map((e) => (e.tagName === "H3" ? `# ${e.textContent}` : e.getAttribute("aria-label")));
    expect(words).toEqual(["Discover", "Apps", "Agents", "Models", "Tool servers", "# taOS", "Studios", "Plugins", "Themes", "# Yours", "Installed", "Updates"]);
  });

  it("opens with the section asked for, also under its old name", async () => {
    await open("mcp-servers");
    expect(screen.getByRole("button", { name: "Tool servers" }).getAttribute("aria-current")).toBe("page");
    expect(resolveSection("Dev-Tools")).toBe("apps");
    expect(resolveSection("linux-apps")).toBe("apps");
    expect(resolveSection("nonsense")).toBeUndefined();
  });

  it("says the heading on the page of a phone", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: /max-width/.test(q), media: q, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false, onchange: null }));
    render(<StoreApp windowId="t" section="plugins" />);
    await screen.findByRole("tablist", { name: "Store sections" });
    expect(await screen.findByText("taOS")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Updates" }));
    expect(screen.getByText("Yours")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Apps" }));
    expect(screen.queryByText("taOS")).toBeNull();
    expect(screen.queryByText("Yours")).toBeNull();
  });
});
