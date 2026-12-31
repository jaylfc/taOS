/** Faults found reading the new look, each through the rendered app. */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, renderHook, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { StoreApp } from "./index";
import { useStoreFiltering } from "./use-store-filtering";
import { fitOf } from "./words";
import type { CatalogApp } from "./types";

const base = { version: "1", installed: false };
const APPS = [
  { ...base, id: "gitea", name: "Gitea", type: "service", category: "dev-tool", description: "Git at home", stars: 5 },
  { ...base, id: "searx", name: "SearX", type: "service", description: "Private search" },
  { ...base, id: "oldtool", name: "OldTool", type: "service", category: "dev-tool", description: "Old", hardware_tiers: { nowhere: "full" } },
  { ...base, id: "oldsvc", name: "OldService", type: "service", category: "infrastructure", description: "Older", hardware_tiers: { nowhere: "full" } },
  { ...base, id: "big", name: "BigModel", type: "model", description: "Big", hardware_tiers: { "x86-cuda-12gb": "full" } },
  { ...base, id: "plug", name: "Plug", type: "plugin", description: "A plugin" },
  { ...base, id: "srv", name: "ToolSrv", type: "mcp", description: "A server" },
];
const TARGETS = [
  { name: "local", label: "Controller", type: "local", tier_id: "x86-cuda-12gb" },
  { name: "gpu-box", label: "gpu-box", type: "remote", tier_id: "x86-cuda-12gb" },
];
const RED = { result: "err", compat: "red", reason: "too big", near_miss: { blocked_by: "disk", short_by_mb: 900 }, suggestions: [] };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

let catalogDown = false;
let saveStatus = 200;
let calls: Array<{ url: string; method: string; body: any }> = [];

beforeEach(() => {
  catalogDown = false;
  saveStatus = 200;
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url);
    calls.push({ url: u, method: init?.method ?? "GET", body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
    if (u === "/api/store/catalog") return catalogDown ? json({}, 503) : json(APPS);
    if (u === "/api/cluster/install-targets") return json(TARGETS);
    if (u === "/api/store/installed-v2") return json({ installed: [] });
    if (u === "/api/agents" || u === "/api/themes") return json([]);
    if (u === "/api/apps/optional/catalog") return catalogDown ? json({}, 503) : json({ apps: [{ id: "reddit", version: "2", installed: true, update_available: true }] });
    if (u === "/api/store/resolve-batch") return json({ results: { big: RED } });
    if (u === "/api/store/resolve") return json(RED);
    if (u === "/api/store/install-v2") return json({ status: "installed" });
    if (u === "/api/preferences/themes") return json({}, saveStatus);
    return new Response(null, { status: 404 });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.localStorage.clear(); });

const posts = (url: string) => calls.filter((c) => c.url === url && c.method === "POST");
const sections = () => within(screen.getByRole("navigation", { name: "Store sections" }));
const loaded = () => waitFor(() => expect(screen.queryByRole("status", { name: "Loading the Store" })).toBeNull());
async function open(section: string) {
  render(<StoreApp windowId="t" />);
  await screen.findByRole("navigation", { name: "Store sections" });
  await loaded();
  fireEvent.click(sections().getByRole("button", { name: section }));
}
const search = () => screen.getByRole("searchbox", { name: "Search the Store" });

async function onPhone(run: () => Promise<void>) {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: true, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
  const width = window.innerWidth;
  window.innerWidth = 390;
  try {
    render(<StoreApp windowId="t" />);
    await screen.findByRole("tablist", { name: "Store sections" });
    await loaded();
    await run();
  } finally {
    window.innerWidth = width;
  }
}

async function getFromPage(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
  const page = screen.getByRole("article", { name });
  fireEvent.click(within(page).getByRole("button", { name: `Install ${name}` }));
  await waitFor(() => expect(posts("/api/store/install-v2")).toHaveLength(1));
  return posts("/api/store/install-v2")[0]!.body.target_remote;
}

describe("the app page installs where its list did (5FBX)", () => {
  const pickBox = () => fireEvent.click(within(screen.getByRole("group", { name: "Filter by device" })).getByRole("button", { name: /gpu-box/ }));

  it("from a search on Discover", async () => {
    await open("Discover");
    fireEvent.change(search(), { target: { value: "gitea" } });
    pickBox();
    expect(await getFromPage("Gitea")).toBe("gpu-box");
  });

  it("from a phone list", async () => {
    window.localStorage.setItem("taos.store.filter.anon.default", JSON.stringify({ devices: ["gpu-box"], backends: [] }));
    await onPhone(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Apps" }));
      expect(await getFromPage("Gitea")).toBe("gpu-box");
    });
  });
});

describe("the app page and the resolver (5FAm)", () => {
  it("says a model will not run, and never that it runs well", async () => {
    await open("Models");
    fireEvent.click(await screen.findByRole("button", { name: "BigModel" }));
    const page = screen.getByRole("article", { name: "BigModel" });
    expect(page).toHaveTextContent("Won't run: Not enough disk space");
    expect(page).not.toHaveTextContent("Runs well");
  });

  it("asks again for another machine", async () => {
    await open("Models");
    fireEvent.click(await screen.findByRole("button", { name: "BigModel" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Install on" }), { target: { value: "gpu-box" } });
    await waitFor(() => expect(posts("/api/store/resolve").map((c) => c.body.target_remote)).toEqual(["gpu-box"]));
    await waitFor(() => expect(screen.getByRole("article", { name: "BigModel" })).toHaveTextContent("Won't run: Not enough disk space"));
  });

  it("claims nothing for a machine whose hardware is unknown (5FBn)", () => {
    expect(fitOf({ hardware_tiers: { a: "full" } } as unknown as CatalogApp, "unknown")).toBeNull();
  });
});

describe("lists", () => {
  it("See all reaches the MCP servers of the shelf too (5FAr)", async () => {
    await open("Discover");
    fireEvent.click(screen.getByRole("button", { name: "All MCP servers" }));
    expect(screen.getByRole("button", { name: "ToolSrv" })).toBeInTheDocument();
    fireEvent.click(sections().getByRole("button", { name: "Discover" }));
    fireEvent.click(screen.getByRole("button", { name: "All plugins" }));
    expect(screen.getByRole("button", { name: "Plug" })).toBeInTheDocument();
  });

  it("keeps the chip of a kind that only has incompatible apps (5FA-), and narrows those too (5FBC)", async () => {
    window.localStorage.setItem("taos.store.filter.anon.default", JSON.stringify({ devices: ["local"], backends: [] }));
    await open("Apps");
    fireEvent.click(screen.getByRole("button", { name: "Tools" }));
    fireEvent.click(screen.getByRole("button", { name: /show .*won't run/i }));
    expect(screen.getByRole("button", { name: "OldTool" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "OldService" })).toBeNull();
    expect(screen.getByRole("button", { name: /hide 1 model that/i })).toBeInTheDocument();
  });

  it("lets the long show button wrap (5FAu)", async () => {
    window.localStorage.setItem("taos.store.filter.anon.default", JSON.stringify({ devices: ["local"], backends: [] }));
    await open("Apps");
    const toggle = screen.getByRole("button", { name: /show .*won't run/i });
    expect(toggle).toHaveClass("whitespace-normal", "h-auto", "max-w-full");
    expect(toggle).not.toHaveClass("whitespace-nowrap");
  });

  it("gives a chosen filter pill a ring that shows on its own fill (5FAj)", async () => {
    await open("Apps");
    const pill = within(screen.getByRole("group", { name: "Filter by device" })).getByRole("button", { name: /gpu-box/ });
    fireEvent.click(pill);
    // a ring that stands off the fill; an accent ring flush on an accent fill is not seen
    expect(pill).toHaveClass("focus-visible:outline-offset-2", "focus-visible:outline-accent");
    expect(pill).not.toHaveClass("focus-visible:ring-inset");
  });

  it("keeps a chosen backend while Themes is open (5FBl)", () => {
    const onBackendsChange = vi.fn();
    renderHook(() => useStoreFiltering({
      // a backend some app of the catalogue offers on that machine
      apps: [{ ...APPS[0], hardware_tiers: { "x86-cuda-12gb": "full" }, variants: [{ id: "a", name: "A", backend: ["cuda"] }] }] as unknown as CatalogApp[], query: "", section: "themes",
      installTargets: TARGETS as never, selectedDevices: ["local"], selectedBackends: ["cuda"],
      compatMap: new Map(), onBackendsChange,
    }));
    expect(onBackendsChange).not.toHaveBeenCalled();
  });
});

describe("page, search, tabs and retry", () => {
  it("leaves the focus in the search field when typing closes a page (5FBN)", async () => {
    await open("Apps");
    const row = screen.getByRole("button", { name: "Gitea" });
    row.focus();
    fireEvent.click(row);
    search().focus();
    fireEvent.change(search(), { target: { value: "git" } });
    expect(screen.queryByRole("article", { name: "Gitea" })).toBeNull();
    expect(search()).toHaveFocus();
  });

  it("labels the phone's panel from its tab (5FBR)", async () => {
    await onPhone(async () => {
      const tab = screen.getByRole("tab", { name: "Apps" });
      fireEvent.click(tab);
      const panel = screen.getByRole("tabpanel");
      expect(tab.getAttribute("aria-controls")).toBe(panel.id);
      expect(panel.getAttribute("aria-labelledby")).toBe(tab.id);
    });
  });

  it("asks for the taOS apps' updates again on Try again (5FBi)", async () => {
    catalogDown = true;
    await open("Updates");
    catalogDown = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("region", { name: "taOS Apps" })).toHaveTextContent("Included in next system update");
  });

  it("says when a theme could not be saved, and offers it again (5FBe)", async () => {
    saveStatus = 503;
    await open("Themes");
    fireEvent.click(screen.getByRole("button", { name: "Apply the taOS Light theme" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be saved");
    expect(screen.queryByRole("status", { name: "taOS Light in use" })).toBeNull();
    saveStatus = 200;
    fireEvent.click(screen.getByRole("button", { name: "Apply the taOS Light theme" }));
    expect(await screen.findByRole("status", { name: "taOS Light in use" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
