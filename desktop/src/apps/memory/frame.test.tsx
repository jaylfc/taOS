import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SESSION_EXPIRED_EVENT } from "@/lib/auth-guard";
import { button, DAY, flush, go, nav, open, press, user } from "./test-app";

afterEach(() => vi.unstubAllGlobals());

const names = () => nav().getAllByRole("button").map((b) => b.getAttribute("aria-label"));

// a documentation address, built from parts so that no scan takes it for a real one
const OTHER = [192, 0, 2, 9].join(".");

describe("Memory frame and overview", () => {
  it("has the native pages, names and figures", async () => {
    await open();
    expect(names()).toEqual(["Overview", "Sessions", "How it works", "Agents", "Settings"]);
    expect(screen.getByRole("heading", { level: 1, name: "Memory is working" })).toBeTruthy();
    for (const words of ["Events kept", "12,480", "46.2 MB on disk", "Facts it knows", "612", "about 184 things", "Last sorted day", "Who it remembers for"]) {
      expect(screen.getByText(words), words).toBeTruthy();
    }
    expect(screen.getAllByText("Not reported")).toHaveLength(2);
  });

  it("hides what the backend cannot do, and shows all when it says nothing", async () => {
    await open({ "/api/memory/backend/capabilities": { capabilities: ["kg"] } });
    expect(names()).toEqual(["Overview", "Agents", "Settings"]);
  });

  it("leaves out a number nobody sends and calls an unread one not known", async () => {
    await open({ "/api/memory/stats": 500 });
    expect(screen.queryByText("KG Entities")).toBeNull();
    expect(screen.getAllByText("Not known").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText("The numbers could not be read")).toBeTruthy();
    expect(screen.queryByText("server words")).toBeNull();
  });

  it("says what needs attention and leads there", async () => {
    await open({ "/api/settings/memory-url": { url: `http://${OTHER}:7900`, is_local: false, reachable: false } });
    expect(screen.getByText("The memory service is not answering")).toBeTruthy();
    expect(document.body.textContent).not.toContain(OTHER);
    await press(button("Look"));
    expect(screen.getByRole("heading", { level: 1, name: "Settings" })).toBeTruthy();
    expect(document.body.textContent).not.toContain(OTHER);
  });

  it("asks nothing while it is left alone", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const s = await open();
      const before = s.mock.mock.calls.length;
      await act(async () => { await vi.advanceTimersByTimeAsync(120_000); });
      expect(s.mock.mock.calls.length).toBe(before);
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not promise a member sessions the controller keeps to administrators", async () => {
    await open({ "/auth/status": user({ is_admin: false }), "/api/memory/catalog/stats": 403 });
    expect(screen.getByRole("heading", { level: 1, name: "Only an administrator sees the sessions" })).toBeTruthy();
    expect(names()).toEqual(["Overview", "How it works", "Agents", "Settings"]);
    expect(screen.queryByText("The sessions could not be counted")).toBeNull();
    expect(screen.queryByText("Last sorted day")).toBeNull();
  });

  it("tells a member in words and asks for nothing only an administrator may see", async () => {
    const s = await open({ "/auth/status": user({ is_admin: false }) });
    expect(screen.getByRole("heading", { level: 1, name: "You can read the sessions" })).toBeTruthy();
    for (const url of ["/api/memory/stats", "/api/settings/memory-url", "/api/memory/backend/capabilities"]) {
      expect(s.count(url)).toBe(0);
    }
    await go("How it works");
    expect(screen.getByText("Only an administrator can sort")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Sort yesterday" })).toBeNull();
    await go("Agents");
    expect(screen.getByText("Only an administrator sees how an agent is set")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mira" })).toBeNull();
    await go("Settings");
    expect(screen.getByText("Built-in default")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Change/ })).toBeNull();
    expect(s.count("/api/memory/settings")).toBe(0);
  });

  it("stays closed when the account cannot be checked", async () => {
    const s = await open({ "/auth/status": 500 });
    expect(screen.getByRole("alert").textContent).toContain("could not be checked");
    expect(s.mock.mock.calls.map((c) => c[0])).toEqual(["/auth/status"]);
  });

  it("drops what one person read when another signs in", async () => {
    const s = await open();
    await go("Sessions");
    await press(button(/^Backup plan/));
    expect(screen.getByText("On the office machine.")).toBeTruthy();
    s.table["/auth/status"] = user({ id: "2", is_admin: false });
    s.table[`/api/memory/catalog/date/${DAY}`] = [];
    fireEvent.focus(window);
    await flush();
    expect(screen.queryByText("On the office machine.")).toBeNull();
    expect(screen.queryByText("Backup plan for the studio")).toBeNull();
  });

  it("clears the page when the session ends", async () => {
    const s = await open();
    await go("Sessions");
    await press(button(/^Backup plan/));
    s.table["/auth/status"] = { authenticated: false, user: null };
    act(() => { window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT)); });
    await flush();
    expect(document.body.textContent).not.toContain("office machine");
    expect(screen.getByRole("heading", { name: "Sign in to see Memory" })).toBeTruthy();
  });

  it("opens the menu of a section by right-click and by the arrows moves between them", async () => {
    await open();
    const first = nav().getByRole("button", { name: "Overview" });
    first.focus();
    fireEvent.keyDown(first, { key: "ArrowDown" });
    expect(document.activeElement).toBe(nav().getByRole("button", { name: "Sessions" }));
    fireEvent.contextMenu(nav().getByRole("button", { name: "Agents" }));
    await press(screen.getByRole("menuitem", { name: "Open Agents" }));
    expect(screen.getByRole("heading", { level: 1, name: "Agents" })).toBeTruthy();
  });

  it("is a list, then a page, on a phone, with a way back", async () => {
    const real = window.matchMedia;
    window.matchMedia = ((q: string) => ({ matches: /max-width|pointer: coarse/.test(q), media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} })) as unknown as typeof window.matchMedia;
    const width = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 390 });
    try {
      await open();
      expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
      await go("How it works");
      expect(screen.getByRole("heading", { level: 1, name: "How it works" })).toBeTruthy();
      expect(screen.queryByRole("navigation", { name: "Memory sections" })).toBeNull();
      await press(button("Back to Memory"));
      expect(document.activeElement).toBe(nav().getByRole("button", { name: "How it works" }));
    } finally {
      window.matchMedia = real;
      Object.defineProperty(window, "innerWidth", { configurable: true, value: width });
    }
  });

  it("opens on the page it was asked for", async () => {
    await open({}, { page: "settings" });
    expect(screen.getByRole("heading", { level: 1, name: "Settings" })).toBeTruthy();
  });
});
