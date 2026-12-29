import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, renderHook, act } from "@testing-library/react";
import { json } from "./agents-look.setup";

vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));

import { useAgentsData } from "../agents/use-agents-data";
import { AgentTracesPanel } from "../agents/AgentTracesPanel";

const full = { state: "soft", used_gib: 9, quota_gib: 10, percent: 90 };

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("disk warnings", () => {
  it("keeps the other agents' warnings when one is read again", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) => (url.endsWith("/disk") ? json(full) : json([]))));
    const { result } = renderHook(() => useAgentsData());
    await act(async () => { await result.current.fetchDiskStates(["ada", "bo"], true); });
    await act(async () => { await result.current.fetchDiskStates(["ada"]); });
    expect(Object.keys(result.current.diskStates).sort()).toEqual(["ada", "bo"]);
    await act(async () => { await result.current.fetchDiskStates(["ada"], true); });
    expect(Object.keys(result.current.diskStates)).toEqual(["ada"]);
  });
});

describe("traces that cannot be read", () => {
  it("says so instead of saying there are none", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json({}, false, 500)));
    render(<AgentTracesPanel agentName="ada" />);
    expect(await screen.findByText(/traces could not be read/i)).toBeInTheDocument();
    expect(screen.queryByText("No traces yet")).toBeNull();
  });

  it("keeps the older rows", async () => {
    vi.useFakeTimers();
    let ok = true;
    vi.stubGlobal("fetch", vi.fn(() =>
      ok ? json({ events: [{ id: "1", kind: "message_in", created_at: 0, payload: { text: "hello there" } }] }) : Promise.reject(new Error("down")),
    ));
    render(<AgentTracesPanel agentName="ada" />);
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
    const rows = () => screen.queryByText("No traces yet") === null;
    expect(rows()).toBe(true);
    ok = false;
    await act(async () => { await vi.advanceTimersByTimeAsync(10_100); });
    expect(screen.getByText(/traces could not be read/i)).toBeInTheDocument();
    expect(screen.queryByText("No traces yet")).toBeNull();
    expect(screen.getByText("1 event shown from before.")).toBeInTheDocument();
  });
});
