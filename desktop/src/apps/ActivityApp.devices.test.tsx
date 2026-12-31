import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ActivityApp } from "./ActivityApp";
import { flush, NEVER, open, stub } from "./activity/test-app";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  localStorage.clear();
});

const URL_DEVICES = "/api/activity/devices";
const GIB = 1024 ** 3;

// the shape of tinyagentos/device_stats.py
const stats = (over: Record<string, unknown> = {}) => ({
  cpu: { cores: [{ core: 0, load_percent: 31, freq_khz: 2_400_000 }, { core: 1, load_percent: null, freq_khz: null }], load_avg: [1, 0.5, 0.2], overall_percent: 33 },
  memory: { total_mb: 16384, used_mb: 8192, available_mb: 8192, percent: 50, swap_total_mb: 0, swap_used_mb: 0, swap_percent: 0 },
  npu: { cores: null, freq_hz: null, type: null, tops: null },
  gpus: [
    { index: 0, model: "GeForce RTX 3060", type: "nvidia", load: 41, vram: { percent: 50, used_mb: 6144, total_mb: 12288 }, temperature: 61, watts: 90.4 },
    { index: 1, model: "GeForce GTX 1050 Ti", type: "nvidia", load: 7, vram: { percent: 25, used_mb: 1024, total_mb: 4096 }, temperature: 44, watts: null },
  ],
  thermal: [{ name: "coretemp", temp_c: 52 }],
  disk: [{ name: "/", used: 100 * GIB, total: 400 * GIB }, { name: "/data", used: 500 * GIB, total: 800 * GIB }],
  network: [{ name: "eth0", rx_bps: 1_250_000, tx_bps: 125_000, rx_total: 5, tx_total: 6 }],
  ...over,
});
const device = (name: string, over: Record<string, unknown> = {}) => ({
  id: name, name, role: "worker", online: true, updated_at: 1, age_seconds: 2,
  hardware: { cpu: { model: "Intel(R) Core(TM) i5-10600 CPU @ 3.30GHz", cores: 12 }, ram_mb: 16384 },
  stats: stats(), ...over,
});
const controller = { ...device("pi"), id: "local", role: "controller" };
const answer = (...workers: unknown[]) => ({ [URL_DEVICES]: { devices: [controller, ...workers] } });
const ADMIN = { "/auth/me": { user: { is_admin: true } } };
const part = (name: string) => within(screen.getByRole("region", { name }));

describe("Activity: every machine of the cluster", () => {
  it("shows the controller as before and a section for each other machine", async () => {
    await open(answer(device("box one"), device("box-two")));
    expect(screen.getByRole("region", { name: "Processor" })).toBeInTheDocument();
    const names = screen.getAllByRole("region").map((r) => r.getAttribute("aria-label") ?? r.querySelector("h2")?.textContent);
    expect(names.indexOf("Processor")).toBeLessThan(names.indexOf("box one"));
    expect(names.indexOf("box one")).toBeLessThan(names.indexOf("box-two"));
    expect(screen.getByRole("navigation", { name: "Activity sections" })).toHaveTextContent("Every machine");
    expect(part("box one").getByText("Intel Core i5-10600, 12 cores, 16 GB memory")).toBeInTheDocument();
  });

  it("gives each graphics card its own load, memory, temperature and watts", async () => {
    await open(answer(device("box")));
    const first = screen.getByRole("region", { name: "Graphics card 1 on box" });
    expect(first).toHaveTextContent("GeForce RTX 3060, 61 \u00b0C warm, 90 W");
    expect(first).toHaveTextContent("41 %");
    expect(first).toHaveTextContent("6 of 12 GB");
    const second = screen.getByRole("region", { name: "Graphics card 2 on box" });
    expect(second).toHaveTextContent("GeForce GTX 1050 Ti, 44 \u00b0C");
    expect(second).toHaveTextContent("7 %");
    expect(second).not.toHaveTextContent("W");
  });

  it("shows the network and every drive of another machine", async () => {
    await open(answer(device("box")));
    expect(screen.getByRole("region", { name: "Network on box" })).toHaveTextContent("10 Mbit/s in");
    const drives = screen.getByRole("region", { name: "Drives on box" });
    expect(drives).toHaveTextContent("50 % full");
    fireEvent.click(within(drives).getByRole("button", { name: "Drives" }));
    expect(drives).toHaveTextContent("/data: 500 of 800 GB used");
    expect(drives).not.toHaveTextContent("written");   // nobody measured that there
  });

  it("says not known, never zero", async () => {
    await open(answer(device("box", {
      stats: stats({
        cpu: { cores: null, load_avg: null, overall_percent: null },
        memory: { total_mb: null, used_mb: null, available_mb: null, percent: null, swap_total_mb: null, swap_used_mb: null, swap_percent: null },
        gpus: [{ index: 0, model: "RTX", type: "nvidia", load: null, vram: { percent: null, used_mb: null, total_mb: null }, temperature: null, watts: null }],
        thermal: null, disk: null, network: [{ name: "eth0", rx_bps: null, tx_bps: null, rx_total: 1, tx_total: 1 }],
      }),
    })));
    for (const name of ["Processor", "Memory", "Graphics card", "Network", "Drives", "Temperatures"]) {
      expect(part(`${name} on box`).getAllByText("Not known")).toHaveLength(1);
    }
    expect(screen.getByRole("region", { name: "box" })).not.toHaveTextContent(/\b0 (%|kbit)/);
  });

  it("names a core that gave no reading", async () => {
    await open(answer(device("box")));
    const cores = part("box").getByRole("list", { name: "Load of each processor core on box" });
    expect(within(cores).getByLabelText("core 0: 31 %, 2.4 GHz")).toBeInTheDocument();
    expect(within(cores).getByLabelText("core 1: not known")).toBeInTheDocument();
  });

  it("keeps an offline machine with its last figures and their age", async () => {
    await open(answer(device("box", { online: false, age_seconds: 125 })));
    expect(part("box").getByText("Offline")).toBeInTheDocument();
    expect(part("box").getByText(/figures from 2 min ago/)).toBeInTheDocument();
    expect(part("Memory on box").getByText("50 %")).toBeInTheDocument();
  });

  it("says when the figures of a machine that is online are old", async () => {
    await open(answer(device("old", { age_seconds: 45 }), device("new", { age_seconds: 4 })));
    expect(part("old").getByText(/figures from under a minute ago/)).toBeInTheDocument();
    expect(part("new").queryByText(/figures from/)).toBeNull();
  });

  it("tells an administrator why a machine has no figures, and nobody else", async () => {
    const table = answer(device("box", { stats: null, hardware: {} }), device("away", { stats: null, hardware: {}, online: false }));
    const { unmount } = await open({ ...table, ...ADMIN });
    expect(await part("box").findByText(/Update it to see them/)).toBeInTheDocument();
    expect(part("away").getByText("No figures yet.")).toBeInTheDocument();
    unmount();
    await open({ ...table, "/auth/me": { user: { is_admin: false } } });
    expect(part("away").getByText("Offline")).toBeInTheDocument();
    expect(screen.queryByText(/Update it to see them|No figures yet/)).toBeNull();
    expect(part("box").queryByRole("button")).toBeNull();   // nothing to fold
  });

  it("is today's page with one machine, and on an older controller", async () => {
    const { unmount } = await open(answer());
    expect(screen.queryByRole("region", { name: "pi" })).toBeNull();
    unmount();
    await open({ [URL_DEVICES]: 404 });
    expect(screen.getByRole("region", { name: "Processor" })).toBeInTheDocument();
    expect(screen.queryByText(/could not be refreshed/)).toBeNull();
  });

  it("keeps the last sections when a read fails and says so once", async () => {
    const s = await open(answer(device("box"), device("two")));
    s.table[URL_DEVICES] = 500;
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await flush();
    expect(screen.getByRole("region", { name: "box" })).toBeInTheDocument();
    expect(screen.getAllByText("The figures of the other machines could not be refreshed.")).toHaveLength(1);
  });

  it("reads every five seconds, and never twice at once", async () => {
    vi.useFakeTimers();
    const s = stub(answer(device("box")));
    render(<ActivityApp windowId="w" />);
    await act(() => vi.advanceTimersByTimeAsync(20_100));
    expect(s.count(URL_DEVICES)).toBe(5);
    s.table[URL_DEVICES] = NEVER;
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(s.count(URL_DEVICES)).toBe(6);
  });

  it("folds a machine and remembers it on this device", async () => {
    const { unmount } = await open(answer(device("box"), device("two")));
    const fold = () => screen.getByRole("button", { name: "Figures of box" });
    expect(fold()).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(fold());
    expect(screen.queryByRole("region", { name: "Memory on box" })).toBeNull();
    unmount();
    await open(answer(device("box"), device("two")));
    await waitFor(() => expect(fold()).toHaveAttribute("aria-expanded", "false"));
    expect(screen.queryByRole("region", { name: "Memory on box" })).toBeNull();
    expect(screen.getByRole("region", { name: "Memory on two" })).toBeInTheDocument();
  });
});
