import { render, screen, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ActivityApp } from "./ActivityApp";

// #760: Activity's Loaded Models row must use the shared HostBadge for
// worker-hosted models (machine name + screen-reader label) and show no
// badge for models loaded on the controller itself.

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
    memory: { total_mb: 8192, used_mb: 4096, available_mb: 4096, percent: 50, swap_total_mb: 0, swap_used_mb: 0, swap_percent: 0 },
    npu: { cores: [{ core: 0, load_percent: 0 }], freq_hz: 600000000, type: "rknpu", tops: 6 },
    gpu: { load: null, vram_percent: null, vram_used_mb: null, vram_total_mb: null, type: "none" },
    thermal: [{ name: "soc", temp_c: 48.6 }],
    zram: [],
    disk: { io_rate: { read_bps: 1048576, write_bps: 524288 }, usage_percent: 55.5, total_gb: 32, used_gb: 18 },
    network: [{ name: "eth0", rx_bps: 1024, tx_bps: 2048, rx_total: 1000000, tx_total: 2000000 }],
    processes: [{ pid: 1, name: "taosd", user: "root", rss_mb: 128.5, cpu_percent: 1.2 }],
    ...overrides,
  };
}

function baseResponses(overrides: Record<string, { ok: boolean; status?: number; body: unknown }> = {}) {
  return {
    "/api/activity": { ok: true, body: makeActivity() },
    "/api/models/loaded": { ok: true, body: { loaded: [] } },
    "/api/scheduler/stats": { ok: true, body: { submitted: 1, completed: 0, errors: 2, rejected: 1, active: 3, resources: [] } },
    "/api/scheduler/tasks?limit=8": { ok: true, body: { tasks: [] } },
    "/api/cluster/workers": { ok: true, body: [] },
    "/api/activity/models?limit=200": { ok: true, body: { events: [], count: 0, event_types: [] } },
    ...overrides,
  };
}

describe("ActivityApp host badge (#760)", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("badges a worker's loaded model with the shared HostBadge", async () => {
    const worker = {
      name: "gpu-box",
      url: "http://10.0.0.20:8080",
      status: "online",
      last_heartbeat: Date.now() / 1000,
      hardware: { cpu: { model: "x86", cores: 8, soc: "" }, ram_mb: 16384, npu: { type: "none", tops: 0 } },
      backends: [{ name: "ollama", type: "ollama", loaded_models: ["worker-llm"] }],
      capabilities: ["ollama"],
    };
    vi.stubGlobal(
      "fetch",
      mockFetch(baseResponses({ "/api/cluster/workers": { ok: true, body: [worker] } })),
    );
    render(<ActivityApp windowId="win-1" />);
    await flush();

    expect(screen.getByText("worker-llm")).toBeTruthy();
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
  });

  it("shows no badge for a model loaded on the controller", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch(
        baseResponses({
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

    expect(screen.getByText("phi3")).toBeTruthy();
    expect(screen.queryByRole("img", { name: /hosted on/i })).toBeNull();
  });
});
