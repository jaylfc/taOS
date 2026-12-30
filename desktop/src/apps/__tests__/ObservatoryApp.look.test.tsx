import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, act, within } from "@testing-library/react";
import React from "react";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: vi.fn(() => false) }));
vi.mock("@/components/ui", () => ({
  Switch: ({ checked, onCheckedChange, ...rest }: {
    checked?: boolean;
    onCheckedChange?: (v: boolean) => void;
  } & React.HTMLAttributes<HTMLButtonElement>) => (
    <button role="switch" aria-checked={checked} onClick={() => onCheckedChange?.(!checked)} {...rest} />
  ),
}));

import { useIsMobile } from "@/hooks/use-is-mobile";
import { ObservatoryApp } from "../ObservatoryApp";

const fleetBody = {
  agents: [
    {
      handle: "@taOS-dev-kilo-owl-alpha",
      state: "working",
      framework: "kilo",
      holds: { task_id: "tsk-1", project_id: "prj-x", title: "Add tests" },
    },
    {
      handle: "@taOS-dev-hermes-beta",
      state: "idle",
      framework: "",
      holds: null,
    },
  ],
  paused: { global: false, lanes: {} },
  health: { total: 2, working: 1, idle: 1, stale: 0, stale_handles: [], status: "active" },
};

function mockFetch(responses: Record<string, { ok: boolean; status?: number; body: unknown }>) {
  return vi.fn().mockImplementation((input: string, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    let hit = responses[`${method} ${input}`] ?? responses[input] ?? responses["*"];
    if (!hit && method === "GET" && input === "/api/observatory/throttle") {
      hit = { ok: true, body: { global: null, lanes: {} } };
    }
    if (!hit) return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });
    return Promise.resolve({ ok: hit.ok, status: hit.status ?? (hit.ok ? 200 : 500), json: () => Promise.resolve(hit.body) });
  });
}

async function flush() {
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.mocked(useIsMobile).mockReturnValue(false);
});

describe("Observatory new look", () => {
  it("shows loading then the fleet, and has a named search and side column", async () => {
    let resolveFleet: ((v: unknown) => void) | null = null;
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (input === "/api/observatory/fleet") return new Promise((res) => { resolveFleet = (v) => res({ ok: true, status: 200, json: () => Promise.resolve(v) }); });
      if (input === "/api/observatory/throttle") return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ global: null, lanes: {} }) });
      return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<ObservatoryApp windowId="w1" />);
    expect(screen.getByRole("searchbox", { name: /search/i })).toBeInTheDocument();
    await act(async () => { resolveFleet?.(fleetBody); await Promise.resolve(); await Promise.resolve(); });
    await waitFor(() => expect(screen.getAllByRole("button", { name: /@taOS-dev-kilo-owl-alpha/i }).length).toBeGreaterThan(0));
    expect(screen.getAllByRole("button", { name: /@taOS-dev-hermes-beta/i }).length).toBeGreaterThan(0);
  });

  it("filters lanes by search and shows a plain no-match message", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/observatory/fleet": { ok: true, body: fleetBody } }));
    render(<ObservatoryApp windowId="w1" />);
    await screen.findByText("@taOS-dev-kilo-owl-alpha");
    fireEvent.change(screen.getByRole("searchbox", { name: /search/i }), { target: { value: "hermes" } });
    const list = screen.getByRole("list", { name: /fleet lanes/i });
    expect(within(list).queryByText("@taOS-dev-kilo-owl-alpha")).toBeNull();
    expect(within(list).getByText("@taOS-dev-hermes-beta")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("searchbox", { name: /search/i }), { target: { value: "zzzz" } });
    expect(screen.getByText(/no lane matches/i)).toBeInTheDocument();
  });

  it("shows error state with a way to try again when load fails", async () => {
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (input === "/api/observatory/fleet") return Promise.reject(new Error("offline"));
      if (input === "/api/observatory/throttle") return Promise.reject(new Error("offline"));
      return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<ObservatoryApp windowId="w1" />);
    await flush();
    expect(screen.getByRole("alert")).toHaveTextContent(/could not load/i);
    const before = fetchMock.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    await flush();
    expect(fetchMock.mock.calls.length).toBeGreaterThan(before);
  });

  it("shows a lane in the detail pane and keeps long text visible", async () => {
    const long = "A".repeat(120);
    vi.stubGlobal("fetch", mockFetch({
      "GET /api/observatory/fleet": { ok: true, body: { agents: [{ handle: "@long-lane", state: "working", holds: { task_id: "t1", project_id: "p1", title: long } }], paused: { global: false, lanes: {} }, health: { total: 1, working: 1, idle: 0, stale: 0, stale_handles: [], status: "active" } } },
    }));
    render(<ObservatoryApp windowId="w1" />);
    const btn = await screen.findByRole("button", { name: /@long-lane/i });
    fireEvent.click(btn);
    expect(screen.getAllByText(long).length).toBeGreaterThan(0);
  });

  it("offers lane actions from a right click menu", async () => {
    const fetchMock = mockFetch({
      "GET /api/observatory/fleet": { ok: true, body: fleetBody },
      "POST /api/observatory/pause": { ok: true, body: { global: false, lanes: { "@taOS-dev-kilo-owl-alpha": true } } },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<ObservatoryApp windowId="w1" />);
    const row = await screen.findByRole("button", { name: /@taOS-dev-kilo-owl-alpha/i });
    fireEvent.contextMenu(row);
    const item = await screen.findByRole("menuitem", { name: /pause lane/i });
    fireEvent.click(item);
    await flush();
    const post = fetchMock.mock.calls.find((c: unknown[]) => (c[1] as RequestInit)?.method === "POST");
    expect(post?.[0]).toBe("/api/observatory/pause");
    expect(JSON.parse((post?.[1] as RequestInit).body as string)).toEqual({ scope: "@taOS-dev-kilo-owl-alpha", paused: true });
  });

  it("supports keyboard selection and menu keys", async () => {
    vi.stubGlobal("fetch", mockFetch({ "GET /api/observatory/fleet": { ok: true, body: fleetBody } }));
    render(<ObservatoryApp windowId="w1" />);
    const row = (await screen.findAllByRole("button", { name: /@taOS-dev-kilo-owl-alpha/i }))[0]!;
    row.focus();
    expect(document.activeElement).toBe(row);
    fireEvent.keyDown(row, { key: "ArrowDown" });
    fireEvent.keyDown(row, { key: "ArrowUp" });
    fireEvent.keyDown(row, { key: "Tab" });

    fireEvent.keyDown(row, { key: "Enter" });
    fireEvent.keyUp(row, { key: "Enter" });
    await waitFor(() => expect(screen.getAllByText(/@taOS-dev-kilo-owl-alpha/).length).toBeGreaterThan(0));

    fireEvent.contextMenu(row, { clientX: 0, clientY: 0 });
    const menu = await screen.findByRole("menu");
    fireEvent.keyDown(menu, { key: "ArrowDown" });
    fireEvent.keyDown(menu, { key: "ArrowUp" });
    fireEvent.keyDown(menu, { key: "End" });
    fireEvent.keyDown(menu, { key: "Home" });
    fireEvent.keyDown(menu, { key: "Escape" });
    expect(screen.queryByRole("menuitem", { name: /pause lane/i })).toBeNull();
  });

  it("shows list then page on a phone and goes back", async () => {
    vi.mocked(useIsMobile).mockReturnValue(true);
    vi.stubGlobal("fetch", mockFetch({ "GET /api/observatory/fleet": { ok: true, body: fleetBody } }));
    render(<ObservatoryApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: /@taOS-dev-kilo-owl-alpha/i }));
    expect(screen.getByRole("button", { name: /back/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /back/i }));
    expect(screen.queryByRole("button", { name: /back/i })).toBeNull();
    expect(screen.getByRole("heading", { name: /observatory/i })).toBeInTheDocument();
  });

  it("does not ask the server in a loop while idle", async () => {
    vi.useFakeTimers();
    const fetchMock = mockFetch({ "GET /api/observatory/fleet": { ok: true, body: fleetBody } });
    vi.stubGlobal("fetch", fetchMock);
    render(<ObservatoryApp windowId="w1" />);
    await act(async () => { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); });
    const settled = fetchMock.mock.calls.length;
    await act(async () => { vi.advanceTimersByTime(1000); await Promise.resolve(); await Promise.resolve(); });
    expect(fetchMock.mock.calls.length).toBe(settled);
    await act(async () => { vi.advanceTimersByTime(4000); await Promise.resolve(); await Promise.resolve(); });
    const afterOne = fetchMock.mock.calls.length;
    expect(afterOne).toBeGreaterThan(settled);
    expect(afterOne - settled).toBeLessThanOrEqual(4);
    vi.useRealTimers();
  });

  it("lets a phone stop the queue when no lane is there to open", async () => {
    vi.mocked(useIsMobile).mockReturnValue(true);
    const fetchMock = mockFetch({
      "/api/observatory/fleet": { ok: true, body: { agents: [], paused: { global: false, lanes: {} } } },
      "POST /api/observatory/pause": { ok: true, body: {} },
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<ObservatoryApp windowId="w" />);
    await flush();
    fireEvent.click(screen.getByRole("button", { name: "Pause queue" }));
    await flush();
    const sent = fetchMock.mock.calls.find((c: unknown[]) => c[0] === "/api/observatory/pause");
    expect(JSON.parse(String((sent?.[1] as RequestInit).body))).toEqual({ scope: "global", paused: true });
  });

  it("closes the page of a lane that left instead of showing another lane in its place", async () => {
    vi.useFakeTimers();
    try {
      let agents = fleetBody.agents;
      vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => Promise.resolve({
        ok: true, json: () => Promise.resolve(url.endsWith("/fleet") ? { ...fleetBody, agents } : { global: null, lanes: {} }),
      })));
      render(<ObservatoryApp windowId="w" />);
      await act(async () => { await vi.advanceTimersByTimeAsync(10); });
      expect(screen.getByRole("switch", { name: "Pause lane @taOS-dev-kilo-owl-alpha" })).toBeTruthy();
      agents = [fleetBody.agents[1]!];
      await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
      expect(screen.queryByRole("switch")).toBeNull();
      expect(screen.getByText("Choose a lane to see its details.")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });
});
