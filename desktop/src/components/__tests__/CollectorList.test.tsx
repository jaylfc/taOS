import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CollectorList } from "../CollectorList";
import { DEVICES_CHANGED } from "@/lib/devices-changed";

afterEach(() => vi.unstubAllGlobals());

describe("CollectorList", () => {
  it("lists the machines and removes one", async () => {
    let items = [{ collector_id: "c1", machine: "workbench", status: "online" }];
    const fetch = vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") items = [];
      return { ok: true, json: async () => ({ collectors: items }) };
    });
    vi.stubGlobal("fetch", fetch);
    render(<CollectorList />);
    fireEvent.click(await screen.findByRole("button", { name: "Remove workbench" }));
    await waitFor(() => expect(screen.queryByText("workbench")).toBeNull());
    expect(fetch).toHaveBeenCalledWith("/api/coding-sessions/collector/credentials/c1", { method: "DELETE" });
  });

  it("does not let an older list bring a removed machine back", async () => {
    const one = [{ collector_id: "c1", machine: "workbench", status: "online" }];
    let late: (v: unknown) => void = () => {};
    let gets = 0;
    let items = one;
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") {
        items = [];
        return Promise.resolve({ ok: true, json: async () => ({}) });
      }
      if (++gets === 2) return new Promise((resolve) => { late = resolve; });
      const now = items;
      return Promise.resolve({ ok: true, json: async () => ({ collectors: now }) });
    }));
    render(<CollectorList />);
    const button = await screen.findByRole("button", { name: "Remove workbench" });
    act(() => void window.dispatchEvent(new Event(DEVICES_CHANGED)));
    fireEvent.click(button);
    await waitFor(() => expect(screen.queryByText("workbench")).toBeNull());
    await act(async () => late({ ok: true, json: async () => ({ collectors: one }) }));
    expect(screen.queryByText("workbench")).toBeNull();
  });

  it("says when the list cannot be loaded and tries again", async () => {
    let ok = false;
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok,
      json: async () => ({ collectors: [{ collector_id: "c1", machine: "workbench", status: "online" }] }),
    })));
    render(<CollectorList />);
    expect((await screen.findByRole("alert")).textContent).toContain("Could not load");
    ok = true;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText("workbench");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("reads the status again while it stays open", async () => {
    vi.useFakeTimers();
    try {
      let status = "online";
      vi.stubGlobal("fetch", vi.fn(async () => ({
        ok: true,
        json: async () => ({ collectors: [{ collector_id: "c1", machine: "workbench", status }] }),
      })));
      const { unmount } = render(<CollectorList />);
      await act(() => vi.advanceTimersByTimeAsync(0));
      expect(screen.getByText("online")).toBeTruthy();
      status = "offline";
      await act(() => vi.advanceTimersByTimeAsync(10_000));
      expect(screen.getByText("offline")).toBeTruthy();
      unmount();
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });
});
