/** Second reading of the new look: which machine gets it, what is remembered, where links lead. */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, within, act } from "@testing-library/react";
import { StoreApp } from "./index";

const KEY = "taos.store.filter.anon.default";
const base = { version: "1", installed: false };
const APPS = [
  { ...base, id: "gitea", name: "Gitea", type: "service", description: "Git at home", stars: 1000000, hardware_tiers: { t: "full" }, variants: [{ id: "a", name: "A", backend: ["cuda"] }] },
  { ...base, id: "plug", name: "Plug", type: "plugin", description: "A plugin" },
  { ...base, id: "agent", name: "StarAgent", type: "agent-framework", description: "Starred agent", stars: 2000000 },
  { ...base, id: "star-model", name: "StarModel", type: "model", description: "Starred model", stars: 1900000 },
];
const TARGETS = [
  { name: "local", label: "Controller", type: "local", tier_id: "t" },
  { name: "gpu-box", label: "gpu-box", type: "remote", tier_id: "t" },
];
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

let catalogDown = false;
let targetsDown = false;
let calls: Array<{ url: string; method: string; body: any }> = [];

beforeEach(() => {
  catalogDown = false;
  targetsDown = false;
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url);
    calls.push({ url: u, method: init?.method ?? "GET", body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
    if (u === "/api/store/catalog") return catalogDown ? json({}, 503) : json(APPS);
    if (u === "/api/cluster/install-targets") return targetsDown ? json({}, 503) : json(TARGETS);
    if (u === "/api/store/installed-v2") return json({ installed: [] });
    if (u === "/api/agents" || u === "/api/themes") return json([]);
    if (u === "/api/store/install-v2") return json({ error: "no room" }, 507);
    return new Response(null, { status: 404 });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.localStorage.clear(); });

const installs = () => calls.filter((c) => c.url === "/api/store/install-v2");
const sent = async (n = 1) => {
  await waitFor(() => expect(installs()).toHaveLength(n));
  return installs()[n - 1]!.body.target_remote;
};
const remember = (devices: string[], backends: string[] = []) => window.localStorage.setItem(KEY, JSON.stringify({ devices, backends }));
const remembered = () => JSON.parse(window.localStorage.getItem(KEY) ?? "null");
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 60)); });
const sections = () => within(screen.getByRole("navigation", { name: "Store sections" }));
const loaded = () => waitFor(() => expect(screen.queryByRole("status", { name: "Loading the Store" })).toBeNull());

async function open(section: string) {
  render(<StoreApp windowId="t" />);
  await screen.findByRole("navigation", { name: "Store sections" });
  await loaded();
  fireEvent.click(sections().getByRole("button", { name: section }));
}

async function onPhone(run: () => Promise<void>) {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: true, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  const width = window.innerWidth;
  window.innerWidth = 390;
  try {
    render(<StoreApp windowId="t" />);
    await screen.findByRole("tablist", { name: "Store sections" });
    await loaded();
    await settle();
    await run();
  } finally {
    window.innerWidth = width;
  }
}

describe("which machine gets it", () => {
  it("phone Discover installs on the one chosen device", async () => {
    remember(["gpu-box"]);
    await onPhone(async () => {
      fireEvent.click(screen.getAllByRole("button", { name: "Install Gitea" })[0]!);
      expect(await sent()).toBe("gpu-box");
    });
  });

  it("a machine picked on the app page stays on that page", async () => {
    await open("Apps");
    fireEvent.click(screen.getByRole("button", { name: "Gitea" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Install on" }), { target: { value: "gpu-box" } });
    fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));

    fireEvent.click(screen.getByRole("button", { name: "Install Gitea" }));
    expect(await sent(1)).toBe("local");

    fireEvent.contextMenu(screen.getByTestId("store-row-gitea"));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Try again" }));
    expect(await sent(2)).toBe("local");

    fireEvent.click(screen.getByRole("button", { name: "Gitea" }));
    fireEvent.click(within(screen.getByRole("article", { name: "Gitea" })).getByRole("button", { name: "Retry installing Gitea" }));
    expect(await sent(3)).toBe("gpu-box");
  });
});

describe("remembered filters", () => {
  it("wait for the real machine list", async () => {
    remember(["gpu-box"]);
    targetsDown = true;
    await open("Apps");
    await settle();
    expect(remembered().devices).toEqual(["gpu-box"]);
  });

  it("wait for the real catalogue, and come back after Try again", async () => {
    remember(["gpu-box"], ["cuda"]);
    catalogDown = true;
    await open("Apps");
    await settle();
    expect(remembered()).toEqual({ devices: ["gpu-box"], backends: ["cuda"] });
    catalogDown = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(within(screen.getByRole("group", { name: "Filter by device" })).getByRole("button", { name: /gpu-box/ })).toHaveAttribute("aria-pressed", "true"));
  });

  it("keep the backend in a section that has none of it, where it can still be switched off", async () => {
    remember(["local"], ["cuda"]);
    await open("Plugins");
    await settle();
    expect(remembered().backends).toEqual(["cuda"]);
    expect(within(screen.getByRole("group", { name: "Filter by backend" })).getByRole("button", { name: /cuda/i })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("links and focus", () => {
  it("See all of Popular leads to everything Popular showed", async () => {
    await open("Discover");
    const shown = within(screen.getByRole("region", { name: "Popular" })).getAllByTestId(/^store-row-/).map((r) => r.dataset.testid);
    expect(shown.length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "See all: Popular" }));
    for (const id of shown) expect(screen.getByTestId(id!)).toBeInTheDocument();
  });

  it.each(["Back", "Escape"])("%s after the menu's Look closer focuses the row", async (way) => {
    await open("Apps");
    fireEvent.contextMenu(screen.getByTestId("store-row-gitea"));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Look closer" }));
    const back = screen.getByRole("button", { name: "Back to the list" });
    if (way === "Back") fireEvent.click(back);
    else fireEvent.keyDown(back, { key: "Escape" });
    expect(screen.getByRole("button", { name: "Gitea" })).toHaveFocus();
  });
});
