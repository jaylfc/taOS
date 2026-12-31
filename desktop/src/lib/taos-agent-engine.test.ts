import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { watchFailedEngine, type AgentEngine } from "./taos-agent-engine";

const failed = (message: string): AgentEngine => ({ engine: { state: "failed", reason: "busy", percent: null }, message });

describe("watching an engine that failed", () => {
  let open: ((e: AgentEngine) => void)[];
  beforeEach(() => {
    vi.useFakeTimers();
    open = [];
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((done) => {
      open.push((e) => done(new Response(JSON.stringify(e), { status: 200 })));
    })));
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("asks one question at a time, however long an answer takes", async () => {
    const told: string[] = [];
    const stop = watchFailedEngine((e) => told.push(e.message));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(open).toHaveLength(1);
    open[0](failed("first"));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(told).toEqual(["first"]);
    expect(open).toHaveLength(2);
    stop();
  });

  it("tells nothing after the end, and asks no more", async () => {
    const told: string[] = [];
    const stop = watchFailedEngine((e) => told.push(e.message));
    await vi.advanceTimersByTimeAsync(10_000);
    stop();
    open[0](failed("late"));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(told).toEqual([]);
    expect(open).toHaveLength(1);
  });
});
