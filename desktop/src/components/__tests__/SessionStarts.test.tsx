import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SessionPlaces, SessionStarts } from "../SessionStarts";
import { DEVICES_CHANGED } from "@/lib/devices-changed";

const answer = (body: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(body), { status }));

const start = (over = {}) => ({
  id: "r1", place_name: "workbench", device_name: "Slate", tool_name: "Claude Code", mode_name: "Ask",
  risky: false, state: "started", error: "", made_at: 1_800_000_000, others_may_run: false, ...over,
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("SessionPlaces", () => {
  it("shows nothing on a taOS without it, or without machines", async () => {
    for (const reply of [() => answer({}, 404), () => answer({ places: [] })]) {
      const fetch = vi.fn(reply);
      vi.stubGlobal("fetch", fetch);
      const { container } = render(<SessionPlaces deviceId="d1" />);
      await waitFor(() => expect(fetch).toHaveBeenCalled());
      expect(container.textContent).toBe("");
      cleanup();
    }
  });

  it("sends all ticked machines and shows what the server kept", async () => {
    const fetch = vi.fn((_: string, init?: RequestInit) => {
      const on = init ? (JSON.parse(String(init.body)).places as string[]) : ["a"];
      return answer({ places: ["a", "b"].map((id) => ({ id, name: `box-${id}`, on: on.includes(id) })) });
    });
    vi.stubGlobal("fetch", fetch);
    render(<SessionPlaces deviceId="d/1" />);
    const b = await screen.findByRole("switch", { name: "Start coding sessions on box-b" });
    expect(b.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(b);
    await waitFor(() => expect(b.getAttribute("aria-checked")).toBe("true"));
    expect(fetch).toHaveBeenLastCalledWith("/api/devices/d%2F1/session-places",
      expect.objectContaining({ method: "PUT", body: '{"places":["a","b"]}' }));
  });

  it.each([
    [{ on: true, state: "ready" }, ""],
    [{ on: false, state: "not-ticked" }, ""],
    [{ on: true }, ""],
    [{ on: true, state: "setting-up" }, "Being set up"],
    [{ on: true, state: "offline" }, "Not reachable right now"],
    [{ on: true, state: "root-step" }, "Someone with root has to run the setup on its host again"],
    [{ on: true, state: "no-room" }, "Too many containers on that host. Switch off the list of one you do not need"],
    [{ on: false, state: "off" }, "Its list of coding sessions is switched off, so nothing can be started there"],
    [{ on: true, state: "setup-refused", missing: "tuiui" }, "Cannot be set up: tuiui is not installed for this user. taOS tries again by itself"],
    [{ on: true, state: "setup-refused", missing: "unfinished" }, "Cannot be set up: the setup did not finish. taOS tries again by itself"],
    [{ on: true, state: "setup-refused", missing: "<b>" }, "Cannot be set up: something is missing there. taOS tries again by itself"],
  ])("says why a machine is not ready: %o", async (over, text) => {
    vi.stubGlobal("fetch", vi.fn(() => answer({ places: [{ id: "a", name: "box", ...over }] })));
    render(<SessionPlaces deviceId="d1" />);
    await screen.findByRole("switch");
    expect(screen.getByRole("listitem").textContent).toBe(`box${text}`);
  });

  it("looks again by itself until a machine is ready", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let state = "setting-up";
      vi.stubGlobal("fetch", vi.fn(() => answer({ places: [{ id: "a", name: "box", on: true, state }] })));
      render(<SessionPlaces deviceId="d1" />);
      await screen.findByText("Being set up");
      state = "ready";
      await act(() => vi.advanceTimersByTimeAsync(5100));
      expect(screen.queryByText("Being set up")).toBeNull();
      state = "offline";
      await act(() => vi.advanceTimersByTimeAsync(30100));
      expect(screen.queryByText("Not reachable right now")).not.toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not let an older answer undo a change", async () => {
    let late: (v: Response) => void = () => {};
    let gets = 0;
    vi.stubGlobal("fetch", vi.fn((_: string, init?: RequestInit) => {
      const box = (on: boolean) => new Response(JSON.stringify({ places: [{ id: "a", name: "box", on, state: "ready" }] }));
      if (init) return Promise.resolve(box(true));
      return ++gets === 1 ? Promise.resolve(box(false)) : new Promise<Response>((r) => { late = () => r(box(false)); });
    }));
    render(<SessionPlaces deviceId="d1" />);
    const one = await screen.findByRole("switch");
    act(() => void window.dispatchEvent(new Event(DEVICES_CHANGED)));
    fireEvent.click(one);
    await waitFor(() => expect(one.getAttribute("aria-checked")).toBe("true"));
    await act(async () => late(new Response()));
    expect(one.getAttribute("aria-checked")).toBe("true");
  });

  it("keeps the old state when saving fails", async () => {
    vi.stubGlobal("fetch", vi.fn((_: string, init?: RequestInit) =>
      init ? answer({}, 500) : answer({ places: [{ id: "a", name: "box", on: false }] })));
    render(<SessionPlaces deviceId="d1" />);
    const box = await screen.findByRole("switch");
    fireEvent.click(box);
    await screen.findByRole("alert");
    expect(box.getAttribute("aria-checked")).toBe("false");
  });
});

describe("SessionStarts", () => {
  it("shows nothing before anything was started", async () => {
    const fetch = vi.fn(() => answer({ starts: [] }));
    vi.stubGlobal("fetch", fetch);
    const { container } = render(<SessionStarts />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it.each([
    [{ state: "at-computer" }, "Waiting for you at the computer", true],
    [{ state: "failed", error: "no such folder" }, "Not started: no such folder", false],
    [{ state: "started", ending: "asked" }, "Ending, not confirmed yet", true],
    [{ state: "started", ending: "unknown" }, "Cannot be confirmed as ended. Look at the computer", true],
    [{ state: "ended", error: "ended when the computer restarted" }, "Ended when the computer restarted", false],
    [{ state: "started", unreachable: true }, "taOS no longer reaches this container, so it cannot confirm the end. Stopping the container is the sure way", false],
    [{ state: "ended", others_may_run: true }, "Ended. Programs it started may still run", false],
  ])("says how it stands: %o", async (over, text, canEnd) => {
    vi.stubGlobal("fetch", vi.fn(() => answer({ starts: [start(over)] })));
    render(<SessionStarts />);
    expect((await screen.findByRole("listitem")).textContent).toContain(`Ask · ${text}Slate, `);
    expect(screen.queryByRole("button", { name: "End Claude Code on workbench, Ask" }) !== null).toBe(canEnd);
  });

  it("ends one, and asks once more before it stops all", async () => {
    const fetch = vi.fn((_: string, init?: RequestInit) => answer(init ? { asked: true } : { starts: [start()] }));
    vi.stubGlobal("fetch", fetch);
    render(<SessionStarts />);
    fireEvent.click(await screen.findByRole("button", { name: "End Claude Code on workbench, Ask" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/api/session-starts/r1/end", { method: "POST" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "End all and stop starting" })).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "End all and stop starting" }));
    expect(fetch).not.toHaveBeenCalledWith("/api/session-starts/stop-all", expect.anything());
    await waitFor(() => expect(screen.getByRole("button", { name: "Yes, stop" })).toHaveProperty("disabled", false));
    fireEvent.click(screen.getByRole("button", { name: "Yes, stop" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/api/session-starts/stop-all", { method: "POST" }));
  });
});
