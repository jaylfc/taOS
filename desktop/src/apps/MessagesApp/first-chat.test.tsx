import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { renderHook, act } from "@testing-library/react";
import { findAgentDm, useFirstChat } from "./first-chat";

const dm = (id: string, members: string[], type = "dm") => ({ id, type, members });

describe("findAgentDm", () => {
  it("finds the user's two-person DM with that agent only", () => {
    const channels = [
      dm("g", ["user", "sage", "other"]),
      dm("t", ["user", "sage"], "topic"),
      dm("o", ["user", "other"]),
      dm("d", ["user", "sage"]),
    ];
    expect(findAgentDm(channels, "sage")?.id).toBe("d");
    expect(findAgentDm(channels.slice(0, 3), "sage")).toBeUndefined();
    const old = { id: "old", type: "dm", members: ["user", "sage"], settings: { archived: true } };
    expect(findAgentDm([old], "sage")).toBeUndefined();
    expect(findAgentDm([old, ...channels], "sage")?.id).toBe("d");
  });
});

function statusFetch(body: unknown, status = 200) {
  return vi.fn(async (url: string) => {
    if (!url.startsWith("/api/agents/sage/deploy-status")) throw new Error(`unexpected ${url}`);
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  });
}

describe("useFirstChat", () => {
  beforeEach(() => { vi.stubGlobal("fetch", statusFetch({ status: "deploying", name: "sage" })); });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("re-reads channels until the DM appears, then opens it once and stops", async () => {
    vi.useFakeTimers();
    const refresh = vi.fn(async () => {});
    const open = vi.fn();
    const { result, rerender } = renderHook(
      ({ channels }) => useFirstChat("sage", channels, refresh, open),
      { initialProps: { channels: [dm("o", ["user", "other"])] } },
    );
    expect(result.current.waiting).toBe(true);
    await act(async () => { vi.advanceTimersByTime(6000); });
    expect(refresh).toHaveBeenCalledTimes(2);

    rerender({ channels: [dm("o", ["user", "other"]), dm("d", ["user", "sage"])] });
    expect(open).toHaveBeenCalledExactlyOnceWith("d");
    expect(result.current).toEqual({ waiting: false, channelId: "d", failure: undefined });
    // A fresh channel list (every poll, every message) must not re-open it.
    rerender({ channels: [dm("d", ["user", "sage"]), dm("x", ["user", "x"])] });
    expect(open).toHaveBeenCalledOnce();
    await act(async () => { vi.advanceTimersByTime(9000); });
    expect(refresh).toHaveBeenCalledTimes(2);
  });

  it("does nothing without an agent", async () => {
    vi.useFakeTimers();
    const refresh = vi.fn(async () => {});
    const open = vi.fn();
    const { result } = renderHook(() => useFirstChat(undefined, [dm("d", ["user", "sage"])], refresh, open));
    await act(async () => { vi.advanceTimersByTime(9000); });
    expect(refresh).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
    expect(result.current).toEqual({ waiting: false, channelId: undefined, failure: undefined });
    expect(fetch).not.toHaveBeenCalled();
  });

  it("stops waiting and names the error when the deploy failed", async () => {
    vi.useFakeTimers();
    const f = statusFetch({ status: "failed", name: "sage", error: "No room for another agent" });
    vi.stubGlobal("fetch", f);
    const refresh = vi.fn(async () => {});
    const { result } = renderHook(() => useFirstChat("sage", [], refresh, vi.fn()));
    expect(result.current.waiting).toBe(true);
    await act(async () => { vi.advanceTimersByTime(3000); });
    expect(result.current.waiting).toBe(false);
    expect(result.current.failure).toBe("No room for another agent.");
    const calls = refresh.mock.calls.length;
    await act(async () => { vi.advanceTimersByTime(9000); });
    expect(refresh).toHaveBeenCalledTimes(calls);
    expect(f).toHaveBeenCalledOnce();
  });

  it("keeps waiting while the deploy is running or its record is gone", async () => {
    vi.useFakeTimers();
    for (const [body, status] of [[{ status: "deploying" }, 200], [{ error: "No deploy task" }, 404]] as const) {
      vi.stubGlobal("fetch", statusFetch(body, status));
      const refresh = vi.fn(async () => {});
      const { result, unmount } = renderHook(() => useFirstChat("sage", [], refresh, vi.fn()));
      await act(async () => { vi.advanceTimersByTime(9000); });
      expect(result.current).toEqual({ waiting: true, channelId: undefined, failure: undefined });
      expect(refresh).toHaveBeenCalledTimes(3);
      unmount();
    }
  });

  it("stops saying it is setting up once it gives up", async () => {
    vi.useFakeTimers();
    const refresh = vi.fn(async () => {});
    const { result } = renderHook(() => useFirstChat("sage", [], refresh, vi.fn()));
    await act(async () => { vi.advanceTimersByTime(10 * 60 * 1000 + 6000); });
    expect(result.current.waiting).toBe(false);
    expect(result.current.failure).toMatch(/taking longer/i);
  });

  it("keeps checking, more slowly, after it gives up, and opens a DM that arrives late", async () => {
    vi.useFakeTimers();
    const refresh = vi.fn(async () => {});
    const open = vi.fn();
    const { result, rerender } = renderHook(
      ({ channels }) => useFirstChat("sage", channels, refresh, open),
      { initialProps: { channels: [] as ReturnType<typeof dm>[] } },
    );
    await act(async () => { vi.advanceTimersByTime(10 * 60 * 1000 + 6000); });
    expect(result.current.failure).toMatch(/taking longer/i);
    const before = refresh.mock.calls.length;
    await act(async () => { vi.advanceTimersByTime(60 * 1000); });
    expect(refresh.mock.calls.length).toBeGreaterThan(before);
    expect(refresh.mock.calls.length).toBeLessThan(before + 20);
    rerender({ channels: [dm("d", ["user", "sage"])] });
    await act(async () => {});
    expect(open).toHaveBeenCalledWith("d");
    expect(result.current.failure).toBeUndefined();
  });

  it("fails after 3 success polls with no DM", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", statusFetch({ status: "success", name: "sage" }));
    const refresh = vi.fn(async () => {});
    const { result } = renderHook(() => useFirstChat("sage", [], refresh, vi.fn()));
    // Advance by 4 poll intervals (4 * 3000 = 12000ms)
    // Failure should be set after 3 success polls (at 9000ms), so at 12000ms it's still set
    await act(async () => { vi.advanceTimersByTime(12000); });
    expect(result.current.waiting).toBe(false);
    expect(result.current.failure).toMatch(/chat could not be created/i);
  });

  it("opens DM if it appears after first success poll", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", statusFetch({ status: "success", name: "sage" }));
    const refresh = vi.fn(async () => {});
    const open = vi.fn();
    const { result, rerender } = renderHook(
      ({ channels }) => useFirstChat("sage", channels, refresh, open),
      { initialProps: { channels: [] as ReturnType<typeof dm>[] } },
    );
    await act(async () => { vi.advanceTimersByTime(3000); });
    expect(result.current.waiting).toBe(true);
    rerender({ channels: [dm("d", ["user", "sage"])] });
    await act(async () => {});
    expect(open).toHaveBeenCalledWith("d");
    expect(result.current.failure).toBeUndefined();
    expect(result.current.channelId).toBe("d");
  });
});
