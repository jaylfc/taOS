import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { fail, openSettings, type Answer } from "./settings-test-util";

vi.mock("@/lib/hw-detect", () => ({ detectHwClass: vi.fn(async () => "rk3588") }));

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const main = () => within(screen.getByRole("main"));

/** page, route, what is said, what is there once it answers */
const READS: [string, string, RegExp, RegExp][] = [
  ["about", "/api/system", /could not read the hardware/i, /RTX 3090/],
  ["controller", "/api/version", /could not read the address/i, /taos-ab12\.local/],
  ["storage", "/api/settings/storage", /unavailable/i, /12\.0 GB/],
  ["memory", "/api/user-memory/settings", /could not load memory settings/i, /Search queries/],
  ["memory", "/api/settings/memory-url", /could not read the server address/i, /Server address/],
  ["memory", "/api/user-memory/stats", /could not read how much is stored/i, /^Total$/],
  ["memory", "/api/memory-store", /could not load the memory store status/i, /memory store is up to date/i],
  ["updates", "/api/preferences/auto-update", /could not read the update settings/i, /Check for updates automatically/],
  ["updates", "/api/settings/update-check", /could not read the installed version/i, /1\.0\.0-beta\.59/],
  ["updates", "/api/apps/optional/catalog", /could not read the apps/i, /No optional apps installed/],
  ["users", "/auth/users", /could not read who/i, /sam/],
  ["users", "/api/preferences/auto-login", /could not read this setting/i, /Stay signed in/],
  ["logs", "/api/client-logs", /could not read the log/i, /It broke/],
  ["logs", "/api/system-logs/sources", /could not read which other logs/i, /It broke/],
  ["notifications", "/api/notifications/prefs", /could not load notification preferences/i, /Worker joined/],
  ["notifications", "/api/notifications/dnd", /could not read do not disturb/i, /^From$/],
  ["lock", "/api/settings/lock", /could not load the lock screen setting/i, /Swipe/],
  ["demo", "/api/settings/demo-mode", /could not load demo mode/i, /scripted agents/],
  ["performance", "/api/settings/rk3588-performance", /could not load performance mode/i, /full clocks/],
  ["network", "/api/hardware/wifi", /could not load wi-fi state/i, /Harbour House/],
  ["network", "/api/hardware/bluetooth", /could not load bluetooth state/i, /Desk mouse/],
];

describe("a setting that could not be read", () => {
  it.each(READS)("%s: %s says so and reads it on Try again", async (section, route, said, there) => {
    let broken = true;
    const seen = openSettings({ section, routes: {} });
    cleanup();
    const good = seen.routes[route];
    openSettings({ section, routes: { [route]: () => (broken ? fail(500) : good) } });
    const words = await main().findByText(said);
    broken = false;
    const box = words.closest<HTMLElement>("[data-problem]")!;
    fireEvent.click(within(box).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(main().queryByText(said)).toBeNull());
    expect((await main().findAllByText(there)).length).toBeGreaterThan(0);
  });

  it("account: says so instead of leaving the cards out", async () => {
    let broken = false;
    const user = { authenticated: true, user: { username: "alex", is_admin: true, has_pin: true, country: "GB" } };
    openSettings({ section: "dock", routes: { "/auth/status": () => (broken ? fail(500) : user) } });
    broken = true;
    fireEvent.click(screen.getByRole("button", { name: "Account" }));
    const words = await main().findByText(/could not read who is signed in/i);
    broken = false;
    fireEvent.click(within(words.closest<HTMLElement>("[data-problem]")!).getByRole("button", { name: "Try again" }));
    expect(await main().findByText("PIN sign-in")).toBeInTheDocument();
    expect(main().getByLabelText("Country")).toHaveValue("GB");
  });

  it("about: hardware that is not reported is unknown, not none", async () => {
    openSettings({ section: "about", routes: { "/api/system": { hardware: { cpu: { model: "Ryzen 9" } } } } });
    await main().findByText("Ryzen 9");
    expect(main().queryByText("None")).toBeNull();
    expect(main().getAllByText("Not known").length).toBeGreaterThanOrEqual(4);
  });
});

/** page, switch, route it is saved on, answer to the save */
const SAVES: [string, string, string, Answer][] = [
  ["memory", "Capture Conversations", "PUT /api/user-memory/settings", fail(500)],
  ["memory", "Capture Conversations", "PUT /api/user-memory/settings", new Error("offline")],
  ["updates", "Check for updates automatically", "PUT /api/preferences/auto-update", fail(500)],
  ["updates", "Anonymous install ping", "PUT /api/preferences/auto-update", new Error("offline")],
  ["users", "Stay signed in by default", "PUT /api/preferences/auto-login", fail(500)],
  ["notifications", "Do Not Disturb", "PUT /api/notifications/dnd", fail(500)],
  ["notifications", "Worker joined notifications", "PUT /api/notifications/prefs/worker.join", fail(403)],
  ["performance", "Performance mode", "PUT /api/settings/rk3588-performance", fail(500)],
  ["network", "Wi-Fi", "POST /api/hardware/wifi/enabled", fail(503)],
];

describe("a save that failed", () => {
  it.each(SAVES)("%s: %s says so and shows the true value again", async (section, name, route, answer) => {
    const { calls } = openSettings({ section, routes: { [route]: () => answer } });
    const sw = await main().findByRole("switch", { name });
    expect(sw).toBeChecked();
    fireEvent.click(sw);
    // only turning Wi-Fi off asks first
    if (name === "Wi-Fi") fireEvent.click(await screen.findByRole("button", { name: "Turn off" }));
    await waitFor(() => expect(calls.some((c) => `${c.method} ${c.url}` === route)).toBe(true), { timeout: 2000 });
    expect((await main().findAllByRole("alert")).length).toBeGreaterThan(0);
    await waitFor(() => expect(main().getByRole("switch", { name })).toBeChecked());
  });

  it("appearance: a theme that was kept but not saved says so", async () => {
    openSettings({ section: "appearance", routes: { "PUT /api/preferences/themes": fail(403) } });
    fireEvent.click(await main().findByRole("button", { name: "Preview taOS Indigo theme" }));
    fireEvent.click(main().getByRole("button", { name: "Keep" }));
    expect(await main().findByText(/not saved/i)).toBeInTheDocument();
  });

  it("controller: a restart that was refused is not shown as running", async () => {
    openSettings({ section: "controller", routes: { "POST /api/system/restart/prepare": fail(403) } });
    fireEvent.click(await main().findByRole("button", { name: "Restart taOS server" }));
    expect(await main().findByRole("alert")).toHaveTextContent(/could not start the restart/i);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("late answers", () => {
  it("do not put an old value over a newer one", async () => {
    const waiting: ((v: unknown) => void)[] = [];
    openSettings({ section: "logs", routes: { "/api/client-logs": () => new Promise((r) => { waiting.push(r); }) } });
    fireEvent.click(await main().findByRole("button", { name: "warn" }));
    await waitFor(() => expect(waiting).toHaveLength(2));
    const log = (message: string) => ({ items: [{ id: message, level: "warn", message, source: "", url: "", stack: "", created_at: "" }] });
    await act(async () => waiting[1]!(log("new answer")));
    await act(async () => waiting[0]!(log("old answer")));
    expect(main().getByText("new answer")).toBeInTheDocument();
    expect(main().queryByText("old answer")).toBeNull();
  });
});

describe("what needs a confirmation", () => {
  const file = () => new File(["x"], "b.tar.gz", { type: "application/gzip" });

  it("restores only after the question is answered with Restore", async () => {
    const { calls } = openSettings({ section: "backup", routes: { "POST /api/restore": { status: "restored" } } });
    const posts = () => calls.filter((c) => c.url === "/api/restore").length;
    fireEvent.change(await main().findByLabelText("Upload backup file"), { target: { files: [file()] } });
    const ask = screen.getByRole("dialog");
    expect(ask).toHaveTextContent("Restore will overwrite config.yaml and installed data. Continue?");
    fireEvent.click(within(ask).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(posts()).toBe(0);
    fireEvent.change(main().getByLabelText("Upload backup file"), { target: { files: [file()] } });
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Restore" }));
    expect(await main().findByText("restored")).toBeInTheDocument();
    expect(posts()).toBe(1);
  });

  it("removes a person only after the question", async () => {
    const { calls } = openSettings({ section: "users", routes: { "DELETE /auth/users/sam": {} } });
    fireEvent.click(await main().findByRole("button", { name: "Remove sam" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove user" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "DELETE").map((c) => c.url)).toEqual(["/auth/users/sam"]));
  });

  it("offers a person's actions on right-click", async () => {
    openSettings({ section: "users" });
    fireEvent.contextMenu(await main().findByText("sam"));
    expect(screen.getAllByRole("menuitem").map((m) => m.textContent)).toEqual(["Reset password", "Copy invite code", "Remove"]);
    fireEvent.click(screen.getByRole("menuitem", { name: "Remove" }));
    expect(screen.getByRole("dialog", { name: "Remove sam" })).toBeInTheDocument();
  });
});

describe("a change that carries the CSRF token", () => {
  afterEach(() => { document.cookie = "csrf_token=; max-age=0"; });

  it.each([
    ["demo", "Demo mode", "/api/settings/demo-mode"],
    ["account", "Turn off", "/auth/pin"],
  ])("on %s still sends it", async (section, name, url) => {
    document.cookie = "csrf_token=abc";
    openSettings({
      section,
      routes: { "/auth/status": { authenticated: true, user: { username: "alex", is_admin: true, has_pin: true } } },
    });
    const role = section === "demo" ? "switch" : "button";
    fireEvent.click(await screen.findByRole(role, { name }));
    await waitFor(() => {
      const sent = vi.mocked(fetch).mock.calls.find(([u, i]) => String(u) === url && i?.method && i.method !== "GET");
      expect(new Headers(sent?.[1]?.headers).get("X-CSRF-Token")).toBe("abc");
    });
  });
});
