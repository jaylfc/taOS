import { render, screen, act, fireEvent, within, cleanup } from "@testing-library/react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { ActivityApp } from "./ActivityApp";
import { activity, flush, open, section, stub } from "./activity/test-app";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("ActivityApp, the new look", () => {
  it("has five sections, each with one live line", async () => {
    await open();
    for (const [name, line] of [
      ["Now", /Everything on Controller/], ["Models", /1 in memory/], ["Jobs", /1 running/],
      ["Devices", /No devices yet/], ["Programs", /ollama uses the most memory/],
    ] as const) {
      expect(section(name)).toHaveAccessibleDescription(line);
    }
    expect(section("Now")).toHaveAttribute("aria-current", "true");
  });

  it("says each chart in words", async () => {
    await open();
    expect(screen.getByRole("img", { name: "Processor: now 34 %, average 34 %, peak 34 %" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Network in: now 9\.6 Mbit\/s.*Network out: now 0\.7 Mbit\/s/ })).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Processor" })).getByText(/48.°C/)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Temperatures" })).getByText(/nvme 72.°C hot/)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Drives" })).getByText("41 % full")).toBeInTheDocument();
  });

  it("shows what is in memory and what is being worked on", async () => {
    await open();
    expect(within(screen.getByRole("region", { name: "In memory now" })).getByText("qwen")).toBeInTheDocument();
    const work = screen.getByRole("region", { name: "Working on" });
    expect(within(work).getByText("Making a picture")).toBeInTheDocument();
    expect(within(work).getByText("for alex on gpu0")).toBeInTheDocument();
  });

  it("opens each section's page", async () => {
    await open();
    for (const name of ["Models", "Jobs", "Devices", "Programs"]) {
      fireEvent.click(section(name));
      expect(screen.getByRole("heading", { level: 1, name })).toBeInTheDocument();
    }
    expect(screen.getByRole("table", { name: "Top programs" })).toHaveTextContent("ollama");
  });

  it("offers a menu on a loaded model that filters its activity", async () => {
    const { mock } = await open();
    fireEvent.contextMenu(within(screen.getByRole("region", { name: "In memory now" })).getByText("qwen"));
    fireEvent.click(screen.getByRole("menuitem", { name: "Show its activity" }));
    await flush();
    expect(mock).toHaveBeenCalledWith("/api/activity/models?model=qwen&limit=200", expect.anything());
    expect(screen.getByRole("combobox", { name: "Filter by model" })).toHaveValue("qwen");
  });

  it("holds the focus in the restart dialog, closes on Escape and gives it back", async () => {
    const { mock } = await open();
    const ask = screen.getByRole("button", { name: "Restart AI services" });
    ask.focus();
    fireEvent.click(ask);
    const dialog = screen.getByRole("dialog", { name: "Restart AI services" });
    expect(dialog.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(ask);
    expect(mock.mock.calls.some((c) => c[0] === "/api/system/ai-stack/restart")).toBe(false);
  });

  it("says there was nothing to restart, not that it restarted", async () => {
    await open({ "/api/system/ai-stack/restart": { status: "noop", restarted: [], failed: [], results: [] } });
    fireEvent.click(screen.getByRole("button", { name: "Restart AI services" }));
    fireEvent.click(screen.getByRole("button", { name: "Restart" }));
    await flush();
    expect(screen.getByText("Nothing to restart")).toBeInTheDocument();
    expect(screen.queryByText("AI services restarted")).toBeNull();
  });

  it("keeps the last reading and says so when a later read fails", async () => {
    const { table } = await open();
    table["/api/activity"] = 500;
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await flush();
    expect(screen.getByRole("alert")).toHaveTextContent("Showing the last reading");
    expect(screen.getByRole("region", { name: "Memory" })).toBeInTheDocument();
  });

  it("says a refusal in words with a way to try again", async () => {
    await open({ "/api/activity": 403 });
    expect(screen.getByRole("alert")).toHaveTextContent("Activity is not open to this account");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("never says no devices or no models when the list could not be read", async () => {
    await open({ "/api/cluster/workers": 500, "/api/models/loaded": 500 });
    expect(section("Devices")).not.toHaveAccessibleDescription(/No devices/);
    expect(section("Models")).not.toHaveAccessibleDescription(/Nothing in memory/);
    fireEvent.click(section("Devices"));
    expect(screen.getByRole("alert")).toHaveTextContent("could not be read");
    expect(screen.queryByText("No workers registered yet")).toBeNull();
  });

  it("does not say nothing is in memory when only one of the two sources answered empty", async () => {
    await open({ "/api/models/loaded": 500 });
    expect(section("Models")).not.toHaveAccessibleDescription(/Nothing in memory/);
  });

  it("drops an answer that arrives after a newer one", async () => {
    let release: (v: unknown) => void = () => {};
    const { mock } = await open();
    const plain = mock.getMockImplementation()!;
    let calls = 0;
    mock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url !== "/api/activity") return plain(url, init);
      const percent = ++calls === 1 ? 11 : 77;
      if (calls === 1) await new Promise((r) => { release = r; });
      const body = activity({ memory: { ...activity().memory, percent } });
      return { ok: true, status: 200, json: async () => body };
    });
    const refresh = screen.getByRole("button", { name: "Refresh" });
    fireEvent.click(refresh);
    fireEvent.click(refresh);
    await flush();
    await act(async () => { release(null); });
    await flush();
    expect(within(screen.getByRole("region", { name: "Memory" })).getByText("77 %")).toBeInTheDocument();
  });

  it("leaves out a part the controller could not probe, without breaking", async () => {
    // the route answers {} for a network or zram probe that failed
    await open({ "/api/activity": activity({ network: {}, zram: {} }) });
    expect(screen.getByRole("region", { name: "Memory" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Network" })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("asks no more than its timers ask when it is left alone", async () => {
    vi.useFakeTimers();
    const s = stub();
    render(<ActivityApp windowId="w" />);
    await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
    expect(s.count("/api/activity")).toBe(16);
    expect(s.count("/api/models/loaded")).toBe(16);
    expect(s.count("/api/cluster/workers")).toBe(4);
    expect(s.count("/api/activity/models?limit=200")).toBe(1);
    expect(s.count("/api/health-check")).toBe(2);
  });

  it("uses no fixed colours", () => {
    const sources = import.meta.glob(["./activity/*.{ts,tsx}", "./ActivityApp*.tsx", "!./**/*.test.tsx"], {
      query: "?raw", import: "default", eager: true,
    }) as Record<string, string>;
    expect(Object.keys(sources).length).toBeGreaterThan(10);
    const fixed = /#[0-9a-fA-F]{3,8}\b|rgba?\(|\b(?:text|bg|border)-(?:white|zinc|emerald|amber|red|sky|cyan|blue|slate|teal|pink|rose)[-/\b]/;
    for (const [file, text] of Object.entries(sources)) {
      const found = text.split("\n").filter((l) => fixed.test(l) && !/#\d{3,4}\b/.test(l));
      expect(found, file).toEqual([]);
    }
  });
});

describe("ActivityApp on a phone", () => {
  it("shows a list, then a page, and a way back", async () => {
    vi.stubGlobal("innerWidth", 390);
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
    await open();
    expect(screen.getByRole("heading", { level: 1, name: "Activity" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Programs, ollama" }));
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Programs, ollama" }));
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    expect(screen.getByRole("menuitem", { name: "Restart AI services" })).toBeInTheDocument();
  });
});
