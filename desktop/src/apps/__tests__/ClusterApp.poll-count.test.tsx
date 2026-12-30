import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ClusterApp } from "../ClusterApp";

const worker = {
  name: "node-1",
  url: "http://10.0.0.1:8080",
  status: "online",
  last_heartbeat: Date.now() / 1000,
  hardware: {},
  backends: [],
  capabilities: [],
  models: [],
};

describe("ClusterApp polling", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [worker],
    }) as typeof fetch;
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("opening the app and leaving it alone for one minute asks the server exactly as often as before", async () => {
    render(<ClusterApp windowId="test" />);
    await act(async () => {});
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    const calls = (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls.filter(
      ([url]) => String(url).startsWith("/api/cluster/workers"),
    );
    // baseline counted on the old code before the split
    expect(calls.length).toBe(8);
  });
});
