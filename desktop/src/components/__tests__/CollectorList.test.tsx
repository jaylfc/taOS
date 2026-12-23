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
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      if (url === "/api/cluster/workers") return Promise.resolve({ ok: true, json: async () => [] });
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

  it("switches a container off and on again", async () => {
    let items = [{ collector_id: "c1", container_id: "ac-1", machine: "leads on box", status: "online" }];
    const fetch = vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") items = [{ ...items[0]!, collector_id: "ac-1", status: "off" }];
      if (init?.method === "POST") items = [];
      return { ok: true, json: async () => ({ collectors: items }) };
    });
    vi.stubGlobal("fetch", fetch);
    render(<CollectorList />);
    fireEvent.click(await screen.findByRole("button", { name: "Switch off leads on box" }));
    fireEvent.click(await screen.findByRole("button", { name: "Switch on leads on box" }));
    await waitFor(() => expect(screen.queryByText("leads on box")).toBeNull());
    expect(fetch).toHaveBeenCalledWith("/api/coding-sessions/collector/containers/ac-1/on", { method: "POST" });
  });

  it("asks before it ends sessions, and again when there are more", async () => {
    let items = [{ collector_id: "c1", container_id: "ac-1", machine: "leads on box", status: "online" }];
    let running = 1;
    const deletes: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") {
        deletes.push(url.split("/").pop()!);
        if (!url.endsWith(`?ending=${running}`))
          return { ok: false, status: 409, json: async () => ({ error: "sessions_would_end", ending: running }) };
        items = [];
      }
      return { ok: true, status: 200, json: async () => ({ collectors: items }) };
    }));
    render(<CollectorList />);
    const off = { name: "Switch off leads on box" };
    fireEvent.click(await screen.findByRole("button", off));
    await screen.findByText("One session without checks runs there and will be ended.");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(await screen.findByRole("button", off));
    await screen.findByText(/^One session/);
    running = 2;
    fireEvent.click(screen.getByRole("button", { name: "Switch off" }));
    await screen.findByText("2 sessions without checks run there and will be ended.");
    expect(screen.queryByRole("alert")).toBeNull();
    await waitFor(() => expect(screen.getByRole("button", { name: "Switch off" })).toHaveProperty("disabled", false));
    fireEvent.click(screen.getByRole("button", { name: "Switch off" }));
    await waitFor(() => expect(screen.queryByText("leads on box")).toBeNull());
    expect(deletes).toEqual(["c1", "c1", "c1?ending=1", "c1?ending=2"]);
  });

  it("says that nothing was changed when taOS cannot look", async () => {
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => ({
      ok: init?.method !== "DELETE", status: init?.method === "DELETE" ? 500 : 200,
      json: async () => ({ collectors: [{ collector_id: "c1", container_id: "ac-1", machine: "leads on box", status: "online" }] }),
    })));
    render(<CollectorList />);
    fireEvent.click(await screen.findByRole("button", { name: "Switch off leads on box" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "taOS cannot check right now what runs there. Nothing was changed. Try again.");
  });

  it("adds a container on a paired machine, with nothing paired yet", async () => {
    let items: object[] = [];
    const fetch = vi.fn(async (url: string, init?: RequestInit) => {
      // The controller's own machine is in the worker list and is not a paired one.
      if (url === "/api/cluster/workers") {
        return { ok: true, json: async () => [{ name: "local" }, { name: "box" }] };
      }
      if (init?.method === "POST") {
        items = [{ collector_id: "c9", container_id: "ac-9", machine: "leads on box", status: "online" }];
        return { ok: true, json: async () => ({}) };
      }
      return { ok: true, json: async () => ({ collectors: items }) };
    });
    vi.stubGlobal("fetch", fetch);
    render(<CollectorList />);
    fireEvent.click(await screen.findByRole("button", { name: "Add a container" }));
    fireEvent.change(screen.getByLabelText("Container name"), { target: { value: "leads" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await screen.findByText("leads on box");
    expect(fetch).toHaveBeenCalledWith("/api/cluster/workers/box/containers", expect.objectContaining({
      method: "POST", body: JSON.stringify({ name: "leads" }),
    }));
  });

  it("continues with a container after its machine was paired again", async () => {
    let items = [{ collector_id: "ac-1", container_id: "ac-1", worker: "box",
      machine: "leads on box", status: "suspended", can_resume: true }];
    const fetch = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/cluster/workers") return { ok: true, json: async () => [] };
      if (init?.method === "POST") items = [];
      return { ok: true, json: async () => ({ collectors: items }) };
    });
    vi.stubGlobal("fetch", fetch);
    render(<CollectorList />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue with leads on box" }));
    await waitFor(() => expect(screen.queryByText("leads on box")).toBeNull());
    expect(fetch).toHaveBeenCalledWith(
      "/api/cluster/workers/box/containers/ac-1/resume", { method: "POST" });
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

  it("lets anyone switch a set-aside container off, and only an admin continue it", async () => {
    const fetch = vi.fn(async (url: string) => ({
      ok: true,
      json: async () => url === "/api/cluster/workers" ? [] : ({ collectors: [{
        collector_id: "ac-1", container_id: "ac-1", worker: "box", machine: "leads on box",
        status: "suspended", can_resume: false }] }),
    }));
    vi.stubGlobal("fetch", fetch);
    render(<CollectorList />);
    expect(await screen.findByRole("button", { name: "Switch off leads on box" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Continue with leads on box" })).toBeNull();
    expect(screen.getByText("An admin has to continue it.")).toBeTruthy();
  });
});
