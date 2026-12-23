import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SessionPlaces, SessionStarts } from "../SessionStarts";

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
    [{ state: "ended", others_may_run: true }, "Ended. Programs it started may still run", false],
  ])("says how it stands: %o", async (over, text, canEnd) => {
    vi.stubGlobal("fetch", vi.fn(() => answer({ starts: [start(over)] })));
    render(<SessionStarts />);
    await screen.findByText(new RegExp(`^${text}`.replace(/[.]/g, "\\.")));
    expect(screen.queryByRole("button", { name: "End Claude Code on workbench" }) !== null).toBe(canEnd);
  });

  it("ends one, and asks once more before it stops all", async () => {
    const fetch = vi.fn((_: string, init?: RequestInit) => answer(init ? { asked: true } : { starts: [start()] }));
    vi.stubGlobal("fetch", fetch);
    render(<SessionStarts />);
    fireEvent.click(await screen.findByRole("button", { name: "End Claude Code on workbench" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/api/session-starts/r1/end", { method: "POST" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "End all and stop starting" })).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "End all and stop starting" }));
    expect(fetch).not.toHaveBeenCalledWith("/api/session-starts/stop-all", expect.anything());
    await waitFor(() => expect(screen.getByRole("button", { name: "Yes, stop" })).toHaveProperty("disabled", false));
    fireEvent.click(screen.getByRole("button", { name: "Yes, stop" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/api/session-starts/stop-all", { method: "POST" }));
  });
});
