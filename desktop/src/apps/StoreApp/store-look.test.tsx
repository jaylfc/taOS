/**
 * The Store's look and its wiring, through the rendered app: sections, list
 * then page, one action per app posting the same routes with the same data,
 * menus, offline and an idle app that asks nothing.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, within, act } from "@testing-library/react";
import { StoreApp } from "./index";

const APPS = [
  { id: "gitea", name: "Gitea", type: "service", category: "dev-tool", version: "1.2", description: "Git at home", installed: false, repo: "go-gitea/gitea", variants: [{ id: "a", name: "Small" }, { id: "b", name: "Large" }] },
  { id: "searx", name: "SearX", type: "service", category: "infrastructure", version: "1", description: "Private search", installed: true },
];
const TARGETS = [
  { name: "local", label: "Controller", type: "local" },
  { name: "gpu-box", label: "gpu-box", type: "remote" },
];
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

let catalogDown = false;
let uninstallStatus = 200;
let calls: Array<{ url: string; method: string; body: any }> = [];

beforeEach(() => {
  catalogDown = false;
  uninstallStatus = 200;
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url);
    calls.push({ url: u, method: init?.method ?? "GET", body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
    if (u === "/api/store/catalog") return catalogDown ? json({ error: "down" }, 503) : json(APPS);
    if (u === "/api/cluster/install-targets") return json(TARGETS);
    if (u === "/api/store/installed-v2") return json({ installed: [] });
    if (u === "/api/agents" || u === "/api/themes") return json([]);
    if (u === "/api/store/install-v2") return json({ status: "installed" });
    if (u === "/api/preferences/themes") return json({ ok: true });
    if (u === "/api/store/uninstall") return uninstallStatus === 200 ? json({ status: "ok" }) : json({ error: "It is in use" }, uninstallStatus);
    return new Response(null, { status: 404 });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); window.localStorage.clear(); });

const posts = (url: string) => calls.filter((c) => c.url === url && c.method === "POST");
const nav = (name: string) => within(screen.getByRole("navigation", { name: "Store sections" })).getByRole("button", { name });

async function open(section = "Apps") {
  render(<StoreApp windowId="t" />);
  await screen.findByRole("navigation", { name: "Store sections" });
  await waitFor(() => expect(screen.queryByRole("status", { name: "Loading the Store" })).toBeNull());
  fireEvent.click(nav(section));
}

describe("Store sections", () => {
  it("has the native sections in order, then Yours", async () => {
    await open("Discover");
    const names = within(screen.getByRole("navigation", { name: "Store sections" })).getAllByRole("button").map((b) => b.getAttribute("aria-label"));
    expect(names).toEqual(["Discover", "Apps", "Agents", "Models", "Tool servers", "Studios", "Plugins", "Themes", "Installed", "Updates"]);
    expect(screen.getByRole("heading", { name: "Yours" })).toBeInTheDocument();
    expect(nav("Discover").getAttribute("aria-current")).toBe("page");
  });

  it("narrows Apps to developer tools", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Tools" }));
    expect(screen.getByRole("button", { name: "Gitea" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "SearX" })).toBeNull();
  });

  it("shows a theme as in use after Apply saves it", async () => {
    await open("Themes");
    fireEvent.click(screen.getByRole("button", { name: "Apply the taOS Light theme" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/preferences/themes" && c.method === "PUT" && c.body.active_theme_id === "light")).toBe(true));
    expect(await screen.findByRole("status", { name: "taOS Light in use" })).toBeInTheDocument();
  });
});

describe("list, then the app's page", () => {
  it("opens the page, installs with the picked machine and version, and goes back to the row", async () => {
    await open();
    const row = screen.getByRole("button", { name: "Gitea" });
    row.focus();
    fireEvent.click(row);
    const page = screen.getByRole("article", { name: "Gitea" });
    expect(within(page).getByRole("button", { name: "Back to the list" })).toHaveFocus();
    fireEvent.change(within(page).getByRole("combobox", { name: "Install on" }), { target: { value: "gpu-box" } });
    fireEvent.change(within(page).getByRole("combobox", { name: "Version to download" }), { target: { value: "b" } });
    fireEvent.click(within(page).getByRole("button", { name: "Install Gitea" }));
    await waitFor(() => expect(posts("/api/store/install-v2")).toHaveLength(1));
    expect(posts("/api/store/install-v2")[0]!.body).toEqual({ app_id: "gitea", target_remote: "gpu-box", variant_id: "b" });
    fireEvent.keyDown(page, { key: "Escape" });
    expect(screen.queryByRole("article", { name: "Gitea" })).toBeNull();
    expect(row).toHaveFocus();
  });

  it("one click on a row's Get posts once, to the controller", async () => {
    await open();
    const get = screen.getByRole("button", { name: "Install Gitea" });
    fireEvent.click(get);
    fireEvent.click(get);
    await waitFor(() => expect(screen.getByRole("button", { name: "Remove Gitea" })).toBeInTheDocument());
    expect(posts("/api/store/install-v2")).toHaveLength(1);
    expect(posts("/api/store/install-v2")[0]!.body).toEqual({ app_id: "gitea", target_remote: "local" });
  });

  it("says why a removal did not work and keeps the app", async () => {
    uninstallStatus = 409;
    await open("Installed");
    fireEvent.click(screen.getByRole("button", { name: "Remove SearX" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("It is in use");
    expect(posts("/api/store/uninstall")[0]!.body).toEqual({ app_id: "searx" });
    expect(screen.getByRole("button", { name: "Remove SearX" })).toBeInTheDocument();
  });

  it("offers the same actions on right-click", async () => {
    await open();
    fireEvent.contextMenu(screen.getByTestId("store-row-searx"));
    const menu = screen.getByRole("menu");
    expect(within(menu).getAllByRole("menuitem").map((i) => i.textContent)).toEqual(["Look closer", "Remove"]);
    fireEvent.click(within(menu).getByRole("menuitem", { name: "Remove" }));
    await waitFor(() => expect(posts("/api/store/uninstall")).toHaveLength(1));
  });

  it("opens the menu on a long press, and the press does not also open the page", async () => {
    await open();
    vi.useFakeTimers();
    const name = screen.getByRole("button", { name: "Gitea" });
    fireEvent(name, Object.assign(new MouseEvent("pointerdown", { bubbles: true, clientX: 5, clientY: 5 }), { pointerType: "touch" }));
    act(() => { vi.advanceTimersByTime(600); });
    fireEvent.click(name);
    expect(screen.getByRole("menu")).toBeInTheDocument();
    expect(screen.queryByRole("article", { name: "Gitea" })).toBeNull();
    // letting go of a second press is swallowed, so no mouse events follow to close the menu
    fireEvent(name, Object.assign(new MouseEvent("pointerdown", { bubbles: true, clientX: 5, clientY: 5 }), { pointerType: "touch" }));
    act(() => { vi.advanceTimersByTime(600); });
    expect(fireEvent.touchEnd(name)).toBe(false);
    expect(screen.getByRole("menu")).toBeInTheDocument();
  });
});

describe("states", () => {
  it("says it cannot reach the controller, claims nothing is installed, and tries again", async () => {
    catalogDown = true;
    await open();
    expect(screen.getByRole("alert")).toHaveTextContent("Can’t reach the controller");
    expect(screen.queryByRole("button", { name: /^remove /i })).toBeNull();
    catalogDown = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText(/can’t reach the controller/i)).toBeNull());
    expect(screen.getByRole("button", { name: "Gitea" })).toBeInTheDocument();
  });

  it("asks the server nothing while idle", async () => {
    await open();
    await act(async () => { await new Promise((r) => setTimeout(r, 100)); });
    const settled = calls.length;
    await act(async () => { await new Promise((r) => setTimeout(r, 3500)); });
    expect(calls.length).toBe(settled);
  }, 10000);
});

describe("on a phone", () => {
  it("is a list with section tabs, then a page with a way back", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: true, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
    const width = window.innerWidth;
    window.innerWidth = 390;
    try {
      render(<StoreApp windowId="t" />);
      fireEvent.click(await screen.findByRole("tab", { name: "Apps" }));
      fireEvent.click(await screen.findByRole("button", { name: "Gitea" }));
      expect(screen.queryByRole("tablist")).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
      expect(screen.getByRole("tab", { name: "Apps" }).getAttribute("aria-selected")).toBe("true");
    } finally {
      window.innerWidth = width;
    }
  });
});
