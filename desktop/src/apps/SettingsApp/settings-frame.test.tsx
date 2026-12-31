import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { PAGES, SETTINGS } from "./catalogue";
import { fail, openSettings } from "./settings-test-util";

vi.mock("@/lib/hw-detect", () => ({ detectHwClass: vi.fn(async () => "rk3588") }));

const realMatch = window.matchMedia;
beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.matchMedia = realMatch;
});

const nav = () => screen.getByRole("navigation", { name: "Settings sections" });
const rows = () => within(nav()).getAllByRole("button").map((b) => b.getAttribute("aria-label"));
const field = () => screen.getByRole("searchbox", { name: "Search settings" });
const type = (value: string) => fireEvent.change(field(), { target: { value } });
const results = () => within(screen.getByRole("group", { name: "Search results" })).queryAllByRole("button");
const phone = () => {
  window.matchMedia = ((q: string) => ({ ...realMatch(q), matches: true })) as typeof window.matchMedia;
};

describe("the pages", () => {
  it("come in the native order and words, with the web's own pages in place", async () => {
    openSettings();
    await waitFor(() => expect(rows()).toContain("Performance"));
    expect(rows()).toEqual([
      "Appearance", "Dock", "Desktop and windows", "Lock and screen", "Keyboard shortcuts", "Accessibility",
      "Notifications",
      "Network and Bluetooth", "Controller",
      "Storage", "Performance", "Offline model", "Software update", "About",
      "Account", "Users",
      "Memory", "Back up settings",
      "Logs", "Demo mode", "Advanced",
    ]);
    expect(within(nav()).getAllByRole("heading").map((h) => h.textContent)).toEqual([
      "Settings", "This desktop", "Alerts", "Connections", "This computer", "People", "Your data", "More",
    ]);
    expect(screen.getByRole("heading", { name: "Appearance", level: 2 })).toBeInTheDocument();
  });

  it.each([
    ["system", "About"], ["wifi", "Network and Bluetooth"], ["bluetooth", "Network and Bluetooth"],
    ["themes", "Appearance"], ["updates", "Software update"], ["storage", "Storage"], ["account", "Account"],
    ["desktop", "Desktop and windows"], ["lock", "Lock and screen"],
  ])("opens the old section name %s at %s", async (section, title) => {
    openSettings({ section });
    expect(await screen.findByRole("heading", { name: title, level: 2 })).toBeInTheDocument();
  });

  it("say that a page is for administrators, and never load it for others", async () => {
    const { calls } = openSettings({ section: "storage", admin: false });
    expect(await screen.findByText(/only an administrator can open this page/i)).toBeInTheDocument();
    expect(calls.some((c) => c.url.includes("/api/settings/storage"))).toBe(false);
    expect(rows()).not.toContain("Storage");
  });

  it("are these and no others for somebody who is not an administrator", async () => {
    openSettings({ admin: false });
    await act(async () => {});
    expect(rows()).toEqual([
      "Appearance", "Dock", "Desktop and windows", "Lock and screen", "Keyboard shortcuts", "Accessibility",
      "Notifications", "Account", "Users",
    ]);
  });

  it("stay closed for others when a link asks for one of an administrator", async () => {
    const closed = PAGES.filter((p) => p.admin);
    expect(closed.map((p) => p.id)).toEqual([
      "network", "controller", "storage", "performance", "offline_model", "updates", "about", "memory", "backup", "logs", "demo", "advanced",
    ]);
    for (const page of closed) {
      const { calls, unmount } = openSettings({ section: page.id, admin: false });
      expect(await screen.findByText(/only an administrator can open this page/i)).toBeInTheDocument();
      expect(calls.map((c) => c.url).filter((u) => !/auth\/status|cluster\/workers/.test(u)), page.id).toEqual([]);
      unmount();
    }
  });

  it("say when the rights could not be read, and offer another try", async () => {
    let broken = true;
    openSettings({ routes: { "/auth/status": () => (broken ? fail(500) : { authenticated: true, user: { username: "a", is_admin: true } }) } });
    const note = await within(nav()).findByRole("alert");
    expect(note).toHaveTextContent(/some pages are hidden/i);
    expect(rows()).not.toContain("Storage");
    broken = false;
    fireEvent.click(within(note).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(rows()).toContain("Storage"));
  });

  it("are walked with the arrow keys", async () => {
    openSettings({ admin: false });
    const first = within(nav()).getByRole("button", { name: "Appearance" });
    first.focus();
    fireEvent.keyDown(first, { key: "ArrowDown" });
    expect(document.activeElement).toHaveAttribute("aria-label", "Dock");
    fireEvent.keyDown(document.activeElement!, { key: "End" });
    expect(document.activeElement).toHaveAttribute("aria-label", "Users");
  });

  it("have a menu on right-click", async () => {
    openSettings();
    fireEvent.contextMenu(within(nav()).getByRole("button", { name: "Dock" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Open Dock" }));
    expect(screen.getByRole("heading", { name: "Dock", level: 2 })).toBeInTheDocument();
  });
});

describe("search", () => {
  it("finds a page's setting by another word and opens it there", async () => {
    openSettings({ section: "dock" });
    type("dark mode");
    expect(results()[0]).toHaveAccessibleName(/^Light or dark/);
    fireEvent.keyDown(field(), { key: "Enter" });
    expect(await screen.findByRole("heading", { name: "Appearance", level: 2 })).toBeInTheDocument();
    await waitFor(() => expect(document.activeElement).toHaveAttribute("data-setting", "appearance.mode"));
    expect(field()).toHaveValue("");
  });

  it("goes through the results with the arrow keys", () => {
    openSettings();
    type("dock");
    field().focus();
    fireEvent.keyDown(field(), { key: "ArrowDown" });
    expect(document.activeElement).toBe(results()[0]);
    fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
    expect(document.activeElement).toBe(results()[1]);
    fireEvent.keyDown(document.activeElement!, { key: "ArrowUp" });
    fireEvent.keyDown(document.activeElement!, { key: "ArrowUp" });
    expect(document.activeElement).toBe(field());
  });

  it("waits for a page that is still loading", async () => {
    let answer: (v: unknown) => void = () => {};
    openSettings({ routes: { "/api/settings/lock": () => new Promise((r) => { answer = r; }) } });
    type("unlock");
    fireEvent.keyDown(field(), { key: "Enter" });
    await screen.findByRole("heading", { name: "Lock and screen", level: 2 });
    await act(async () => answer({ unlock_method: "pin", has_pin: true, swipe_available: true }));
    await waitFor(() => expect(document.activeElement).toHaveAttribute("data-setting", "lock.method"));
  });

  it("never shows an administrator's setting to somebody else", async () => {
    openSettings({ admin: false });
    type("back up");
    expect(await screen.findByText(/nothing found for/i)).toBeInTheDocument();
    expect(results()).toEqual([]);
  });

  it.each([
    ["wifi", "Wi-Fi"], ["password", "Change password"], ["version", "Installed version"], ["hotkeys", "Keyboard shortcuts"],
    ["wallpaper", "Wallpaper"], ["quiet", "Do Not Disturb"], ["reboot", "Restart taOS"], ["pin", "PIN sign-in"], ["gpu", "Graphics card"],
  ])("%s finds %s", async (word, title) => {
    openSettings();
    await waitFor(() => expect(rows()).toContain("Storage"));
    type(word);
    expect(results().map((r) => r.getAttribute("aria-label")!.split(",")[0])).toContain(title);
  });

  it.each(PAGES.map((p) => [p.title, p] as const))("names only settings that are really on the page %s, and that page ends its loading", async (_title, page) => {
    const { container, unmount } = openSettings({ section: page.id, strict: true });
    const wanted = SETTINGS.filter((s) => s.page === page.id).map((s) => s.id);
    expect(wanted.length, page.id).toBeGreaterThan(0);
    await waitFor(() => {
      const shown = [...container.querySelectorAll("[data-setting]")].map((el) => el.getAttribute("data-setting"));
      expect(wanted.filter((id) => !shown.includes(id)), page.id).toEqual([]);
    });
    await waitFor(() => expect(container.querySelector("main")).not.toHaveTextContent("Loading..."));
    unmount();
  });
});

describe("on a phone", () => {
  it("shows the list, then the page, and Back returns to the row", async () => {
    phone();
    openSettings({ admin: false });
    expect(screen.queryByRole("main")).toBeNull();
    fireEvent.click(within(nav()).getByRole("button", { name: "Dock" }));
    expect(screen.queryByRole("navigation", { name: "Settings sections" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Dock", level: 2 })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back to Settings" }));
    expect(document.activeElement).toHaveAttribute("aria-label", "Dock");
  });

  it("opens straight at the page it was asked for", async () => {
    phone();
    openSettings({ section: "updates" });
    expect(await screen.findByRole("heading", { name: "Software update", level: 2 })).toBeInTheDocument();
  });
});

describe("an idle window", () => {
  it.each(PAGES.map((p) => [p.title, p] as const))("asks the server nothing more on %s, except the page that follows the radios", async (_title, page) => {
    vi.useFakeTimers();
    const { calls, unmount } = openSettings({ section: page.id });
    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
    const before = calls.length;
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
    // Wi-Fi and Bluetooth are read every 10 seconds, the name of their machine every 30
    const later = calls.slice(before).map((c) => c.url);
    const names = later.filter((url) => url === "/api/cluster/this-computer").length;
    expect([later.length - names, names], page.id).toEqual(page.id === "network" ? [12, 2] : [0, 0]);
    unmount();
  });
});

describe("the look", () => {
  it("has no colour of its own in any Settings file", () => {
    const dir = path.resolve(__dirname);
    const files = [...readdirSync(dir).filter((f) => /\.tsx?$/.test(f) && !/test/.test(f)).map((f) => path.join(dir, f)), path.join(dir, "../SettingsApp.tsx")];
    const palette = "slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose";
    const fixed = new RegExp(`#[0-9a-fA-F]{3,8}\\b|\\b(rgba?|hsla?|oklch)\\(|-(white|black)\\b|(text|bg|border|ring|accent|from|to|via|divide)-(${palette})-\\d`);
    expect(files.length).toBeGreaterThan(20);
    expect(files.filter((f) => fixed.test(readFileSync(f, "utf8"))).map((f) => path.basename(f))).toEqual([]);
  });
});
