import { render, screen, act, waitFor, fireEvent, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ActivityApp } from "./ActivityApp";

function mockFetch(
  responses: Record<string, { ok: boolean; status?: number; body: unknown }>,
) {
  return vi.fn().mockImplementation((input: string) => {
    const hit = responses[input];
    if (!hit) throw new Error(`Unmocked fetch: ${input}`);
    return Promise.resolve({
      ok: hit.ok,
      status: hit.status ?? (hit.ok ? 200 : 500),
      json: () => Promise.resolve(hit.body),
    });
  });
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

/** Opens one of the app's five sections from the side column. */
function go(name: "Models" | "Jobs" | "Devices") {
  const nav = screen.getByRole("navigation", { name: "Activity sections" });
  fireEvent.click(within(nav).getByRole("button", { name: new RegExp(`^${name}`) }));
}

/** Opens a meter's "show more". */
const more = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

const meter = (name: string) => within(screen.getByRole("region", { name }));

function makeActivity(overrides: Record<string, unknown> = {}) {
  return {
    timestamp: Date.now(),
    hardware: {
      board: "Raspberry Pi 5",
      cpu: { model: "ARM GPIO rev1", arch: "aarch64", cores: 4, soc: "BCM2712" },
      ram_mb: 8192,
    },
    cpu: {
      cores: [
        { core: 0, load_percent: 12.5, freq_khz: 2400000, governor: "ondemand" },
        { core: 1, load_percent: 80, freq_khz: 2400000, governor: "ondemand" },
      ],
      load_avg: [0.42, 0.35, 0.3],
      overall_percent: 45.3,
    },
    memory: {
      total_mb: 8192,
      used_mb: 4096,
      available_mb: 4096,
      percent: 50,
      swap_total_mb: 0,
      swap_used_mb: 0,
      swap_percent: 0,
    },
    npu: {
      cores: [{ core: 0, load_percent: 0 }],
      freq_hz: 600000000,
      type: "rknpu",
      tops: 6,
    },
    gpu: { load: null, vram_percent: null, vram_used_mb: null, vram_total_mb: null, type: "none" },
    thermal: [{ name: "soc", temp_c: 48.6 }],
    zram: [],
    disk: {
      io_rate: { read_bps: 1048576, write_bps: 524288 },
      usage_percent: 55.5,
      total_gb: 32,
      used_gb: 18,
    },
    network: [{ name: "eth0", rx_bps: 1024, tx_bps: 2048, rx_total: 1000000, tx_total: 2000000 }],
    processes: [{ pid: 1, name: "taosd", user: "root", rss_mb: 128.5, cpu_percent: 1.2 }],
    ...overrides,
  };
}

function schedulerStatsBody() {
  return { submitted: 1, completed: 0, errors: 2, rejected: 1, active: 3, resources: [] };
}

function baseResponses(activity = makeActivity(), overrides: Record<string, { ok: boolean; status?: number; body: unknown }> = {}) {
  return {
    "/api/activity": { ok: true, body: activity },
    "/api/models/loaded": { ok: true, body: { loaded: [] } },
    "/api/scheduler/stats": { ok: true, body: schedulerStatsBody() },
    "/api/scheduler/tasks?limit=8": { ok: true, body: { tasks: [] } },
    "/api/cluster/workers": { ok: true, body: [] },
    // Model Activity feed (#208): its own panel inside the Activity app.
    "/api/activity/models?limit=200": { ok: true, body: { events: [], count: 0, event_types: [] } },
    ...overrides,
  };
}

describe("ActivityApp", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("shows the shapes of what is coming until activity data arrives", async () => {
    vi.stubGlobal("fetch", mockFetch(baseResponses()));
    render(<ActivityApp windowId="win-1" />);
    expect(screen.getByRole("status", { name: "Loading activity" })).toBeTruthy();
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();

    await flush();

    expect(screen.getByRole("heading", { level: 1, name: "Controller" })).toBeTruthy();
    expect(screen.queryByRole("status", { name: "Loading activity" })).toBeNull();
  });

  it("fetches all mount endpoints and renders the header with hardware info", async () => {
    const fetchMock = mockFetch(baseResponses());
    vi.stubGlobal("fetch", fetchMock);
    render(<ActivityApp windowId="win-1" />);
    await flush();

    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Activity" })).toBeTruthy(),
    );
    expect(fetchMock).toHaveBeenCalledWith("/api/activity", expect.anything());
    expect(fetchMock).toHaveBeenCalledWith("/api/models/loaded", expect.anything());
    expect(fetchMock).toHaveBeenCalledWith("/api/scheduler/stats", expect.anything());
    expect(fetchMock).toHaveBeenCalledWith("/api/scheduler/tasks?limit=8", expect.anything());
    expect(fetchMock).toHaveBeenCalledWith("/api/cluster/workers", expect.anything());
    expect(screen.getByText("2 cores, 8 GB memory")).toBeTruthy();
    more("Processor");
    expect(screen.getByText(/Raspberry Pi 5.*aarch64/)).toBeTruthy();
    go("Jobs");
    expect(screen.getByRole("heading", { name: "Jobs" })).toBeTruthy();
    expect(screen.getByRole("listitem", { name: "3 active" })).toBeTruthy();
    expect(screen.getByRole("listitem", { name: "2 errors" })).toBeTruthy();
  });

  it("renders CPU per-core load bars and the overall load", async () => {
    vi.stubGlobal("fetch", mockFetch(baseResponses()));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    expect(meter("Processor").getByText("45 %")).toBeTruthy();
    expect(meter("Processor").getByRole("listitem", { name: "core 0: 13 %, 2.4 GHz" })).toBeTruthy();
    expect(meter("Processor").getByRole("listitem", { name: "core 1: 80 %, 2.4 GHz" })).toBeTruthy();
    more("Processor");
    expect(meter("Processor").getByText(/load 0\.42 0\.35 0\.30/)).toBeTruthy();
  });

  it("renders the NPU card with TOPS and clock when a non-none NPU is reported", async () => {
    vi.stubGlobal("fetch", mockFetch(baseResponses()));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    expect(meter("NPU").getByText(/rknpu.*6 TOPS/)).toBeTruthy();
    more("NPU");
    expect(meter("NPU").getByText("0.60 GHz")).toBeTruthy();
    expect(meter("NPU").getByRole("listitem", { name: "core 0: 0 %" })).toBeTruthy();
  });

  it("renders the GPU card with load and VRAM when an NVIDIA GPU is reported", async () => {
    const activity = makeActivity({
      gpu: {
        type: "nvidia",
        model: "NVIDIA GeForce RTX 3060",
        load: { load_percent: 65, freq_hz: 1800000000 },
        vram_percent: 70,
        vram_used_mb: 8000,
        vram_total_mb: 12000,
      },
    });
    vi.stubGlobal("fetch", mockFetch(baseResponses(activity)));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    expect(meter("Graphics card").getByText("65 %")).toBeTruthy();
    expect(meter("Graphics card").getByText("Load", { exact: true })).toBeTruthy();
    expect(meter("Graphics card").getByText("Memory", { exact: true })).toBeTruthy();
    expect(meter("Graphics card").getByText("7.8 of 11.7 GB")).toBeTruthy();
  });

  it("hides the GPU card when the GPU type is none", async () => {
    vi.stubGlobal("fetch", mockFetch(baseResponses()));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    expect(screen.queryByRole("region", { name: /graphics card/i })).toBeNull();
    expect(screen.queryByText("Stats unavailable")).toBeNull();
  });

  it("renders multiple GPU cards when gpus array is present", async () => {
    const activity = makeActivity({
      gpu: { load: null, vram_percent: null, vram_used_mb: null, vram_total_mb: null, type: "none" },
      gpus: [
        {
          type: "nvidia",
          model: "NVIDIA GeForce RTX 3090",
          load: { load_percent: 45, freq_hz: 1800000000 },
          vram_percent: 50,
          vram_used_mb: 12288,
          vram_total_mb: 24576,
        },
        {
          type: "nvidia",
          model: "NVIDIA GeForce RTX 3060",
          load: { load_percent: 12, freq_hz: 1500000000 },
          vram_percent: 33,
          vram_used_mb: 4096,
          vram_total_mb: 12288,
        },
        {
          type: "intel",
          model: "Intel UHD 770",
          load: null,
          vram_percent: null,
          vram_used_mb: null,
          vram_total_mb: null,
        },
      ],
    });
    vi.stubGlobal("fetch", mockFetch(baseResponses(activity)));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    // one line for each of the three cards
    const [first, second, third] = [1, 2, 3].map((n) => meter(`Graphics card ${n}`));
    expect(first!.getByText(/RTX 3090/)).toBeTruthy();
    expect(first!.getByText("Load")).toBeTruthy();
    expect(first!.getByText("12 of 24 GB")).toBeTruthy();
    expect(second!.getByText(/RTX 3060/)).toBeTruthy();
    expect(second!.getByText("Load")).toBeTruthy();
    expect(second!.getByText("4 of 12 GB")).toBeTruthy();
    // no stats for the Intel card
    expect(third!.getByText(/UHD 770/)).toBeTruthy();
    expect(third!.getByText("Stats unavailable")).toBeTruthy();
  });

  it("shows load, frequency and 'Shares system memory' for an Intel iGPU", async () => {
    const activity = makeActivity({
      gpu: { load: null, vram_percent: null, vram_used_mb: null, vram_total_mb: null, type: "none" },
      gpus: [
        {
          type: "intel",
          model: "Intel UHD Graphics 750",
          load: { load_percent: 5, freq_hz: 1100000000, freq_max_hz: 1200000000 },
          vram_percent: null,
          vram_used_mb: null,
          vram_total_mb: null,
          shared_memory: true,
        },
      ],
    });
    vi.stubGlobal("fetch", mockFetch(baseResponses(activity)));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    expect(meter("Graphics card").getByText(/UHD Graphics 750/)).toBeTruthy();
    expect(meter("Graphics card").getByText("5 %")).toBeTruthy();
    more("Graphics card");
    expect(meter("Graphics card").getByText(/1100 MHz, max 1200 MHz, Shares system memory/)).toBeTruthy();
    expect(screen.queryByText("Stats unavailable")).toBeNull();
  });

  it("renders Intel iGPU with frequency but null load_percent on first sample", async () => {
    const activity = makeActivity({
      gpu: { load: null, vram_percent: null, vram_used_mb: null, vram_total_mb: null, type: "none" },
      gpus: [
        {
          type: "intel",
          model: "Intel UHD Graphics 750",
          // First sample: load_percent is null (no previous RC6 delta), but freq_hz is available
          load: { load_percent: null, freq_hz: 1100000000, freq_max_hz: 1200000000 },
          vram_percent: null,
          vram_used_mb: null,
          vram_total_mb: null,
          shared_memory: true,
        },
      ],
    });
    vi.stubGlobal("fetch", mockFetch(baseResponses(activity)));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    expect(meter("Graphics card").getByText(/UHD Graphics 750/)).toBeTruthy();
    // no load figure and no load chart when load_percent is null
    expect(meter("Graphics card").queryByRole("img", { name: /load/i })).toBeNull();
    expect(meter("Graphics card").getByText("Shares system memory")).toBeTruthy();
    // but the frequency is still there
    more("Graphics card");
    expect(meter("Graphics card").getByText(/1100 MHz/)).toBeTruthy();
    expect(screen.queryByText("Stats unavailable")).toBeNull();
  });

  it("falls back to single gpu when gpus array is empty", async () => {
    const activity = makeActivity({
      hardware: {
        board: "Raspberry Pi 5",
        cpu: { model: "ARM GPIO rev1", arch: "aarch64", cores: 4, soc: "BCM2712" },
        ram_mb: 8192,
        gpu: { type: "nvidia", model: "NVIDIA GeForce RTX 3060", vram_mb: 12288 },
      },
      gpu: {
        type: "nvidia",
        load: { load_percent: 65, freq_hz: 1800000000 },
        vram_percent: 70,
        vram_used_mb: 8000,
        vram_total_mb: 12000,
      },
      gpus: [],
    });
    vi.stubGlobal("fetch", mockFetch(baseResponses(activity)));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    expect(screen.queryByRole("region", { name: "Graphics card 1" })).toBeNull();
    expect(meter("Graphics card").getByText(/RTX 3060/)).toBeTruthy();
  });

  it("renders the memory bar with RAM usage and the disk transfer rates", async () => {
    vi.stubGlobal("fetch", mockFetch(baseResponses()));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    expect(meter("Memory").getByText("50 %")).toBeTruthy();
    expect(meter("Memory").getByText("4 of 8 GB")).toBeTruthy();
    expect(meter("Drives").getByText("56 % full")).toBeTruthy();
    more("Drives");
    expect(meter("Drives").getByText(/read 1 MB\/s, written 512 KB\/s/)).toBeTruthy();
  });

  it("renders loaded models from the controller by name", async () => {
    const activity = makeActivity();
    vi.stubGlobal(
      "fetch",
      mockFetch(
        baseResponses(activity, {
          "/api/models/loaded": {
            ok: true,
            body: {
              loaded: [
                { name: "phi3", backend: "llama.cpp", purpose: "chat", size_mb: 2048, ram_mb: 1536, vram_mb: null },
              ],
            },
          },
        }),
      ),
    );
    render(<ActivityApp windowId="win-1" />);
    await flush();

    go("Models");
    expect(screen.getByRole("heading", { name: "In memory now (1)" })).toBeTruthy();
    expect(screen.getByText("phi3")).toBeTruthy();
    expect(screen.getByText("chat, llama.cpp, 1.5 GB memory")).toBeTruthy();
    expect(screen.getByText("2 GB")).toBeTruthy();
  });

  it("shows the loaded-models empty state when nothing is loaded", async () => {
    vi.stubGlobal("fetch", mockFetch(baseResponses()));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    go("Models");
    expect(screen.getByRole("heading", { name: "In memory now (0)" })).toBeTruthy();
    expect(screen.getByText(/no models currently loaded/i)).toBeTruthy();
  });

  it("renders a cluster worker with status, backends and capabilities", async () => {
    const worker = {
      name: "fedora-lxc-test",
      url: "http://10.228.114.35:8080",
      last_heartbeat: Date.now() / 1000,
      hardware: { cpu: { model: "ARM GPIO rev1", cores: 4, soc: "BCM2712" }, ram_mb: 8192, npu: { type: "rknpu", tops: 6 } },
      backends: [{ name: "llama.cpp", type: "llama.cpp" }],
      capabilities: ["llama.cpp"],
    };
    vi.stubGlobal(
      "fetch",
      mockFetch(baseResponses(makeActivity(), { "/api/cluster/workers": { ok: true, body: [worker] } })),
    );
    render(<ActivityApp windowId="win-1" />);
    await flush();

    go("Devices");
    expect(screen.getByText("1 worker")).toBeTruthy();
    expect(screen.getByText("fedora-lxc-test")).toBeTruthy();
    expect(screen.getByLabelText("Status: online")).toBeTruthy();
    expect(screen.getByLabelText("Current capability: llama.cpp")).toBeTruthy();
    go("Jobs");
    // the worker's hardware is listed among what jobs can run on
    expect(screen.getByRole("list", { name: "What jobs can run on" })).toHaveTextContent("llama.cpp");
  });

  it("shows the cluster empty state when no workers are registered", async () => {
    vi.stubGlobal("fetch", mockFetch(baseResponses()));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    go("Devices");
    expect(screen.getByText(/no workers registered yet/i)).toBeTruthy();
    expect(screen.getByText(/how to add a worker/i)).toBeTruthy();
  });

  it("shows an unavailable state with the error when the activity fetch rejects", async () => {
    const fetchMock = vi.fn().mockImplementation((input: string) => {
      if (input === "/api/activity") return Promise.reject(new Error("Network down"));
      if (input === "/api/models/loaded") return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ loaded: [] }) });
      if (input === "/api/scheduler/stats")
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(schedulerStatsBody()) });
      if (input === "/api/scheduler/tasks?limit=8")
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ tasks: [] }) });
      if (input === "/api/cluster/workers") return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve([]) });
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<ActivityApp windowId="win-1" />);
    await flush();

    expect(screen.getByText(/activity data unavailable/i)).toBeTruthy();
    expect(screen.getByText("Network down")).toBeTruthy();
  });

  it("re-fetches the activity data when the Refresh button is clicked", async () => {
    const fetchMock = mockFetch(baseResponses());
    vi.stubGlobal("fetch", fetchMock);
    render(<ActivityApp windowId="win-1" />);
    await flush();

    const activityCallsBefore = fetchMock.mock.calls.filter((c) => c[0] === "/api/activity").length;

    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await flush();

    const activityCallsAfter = fetchMock.mock.calls.filter((c) => c[0] === "/api/activity").length;
    expect(activityCallsAfter).toBe(activityCallsBefore + 1);
  });

  it("renders the Model activity header with wrap classes for mobile responsiveness", async () => {
    vi.stubGlobal("fetch", mockFetch(baseResponses()));
    render(<ActivityApp windowId="win-1" />);
    await flush();

    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Activity" })).toBeTruthy(),
    );

    go("Models");
    const header = screen.getByRole("heading", { name: "Model activity" });
    expect(header).toHaveClass("whitespace-nowrap");

    const select = screen.getByLabelText("Filter by worker");
    expect(select.parentElement).toHaveClass("flex-wrap");
  });
});
