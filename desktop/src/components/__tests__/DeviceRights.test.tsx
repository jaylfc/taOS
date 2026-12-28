import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DeviceRights, PairingRights } from "../DeviceRights";
import { DEVICES_CHANGED } from "@/lib/devices-changed";

const rights = (tasks: boolean) => [
  { right: "agents:read", on: true },
  { right: "decisions:answer", on: true },
  { right: "sessions:read", on: false },
  { right: "tasks:read", on: tasks },
];
const reply = (body: unknown, ok = true) =>
  Promise.resolve({ ok, status: ok ? 200 : 500, json: async () => body } as Response);

afterEach(() => vi.unstubAllGlobals());

describe("DeviceRights", () => {
  it("shows a named switch per right and saves one change", async () => {
    const fetch = vi
      .fn()
      .mockImplementationOnce(() => reply({ rights: rights(false) }))
      .mockImplementationOnce(() => reply({ rights: rights(true) }));
    vi.stubGlobal("fetch", fetch);
    render(<DeviceRights deviceId="d 1" />);
    const tasks = await screen.findByRole("switch", { name: "See your tasks" });
    for (const name of ["See your agents", "Answer questions", "See your coding sessions"]) {
      expect(screen.getByRole("switch", { name })).toBeTruthy();
    }
    expect(tasks.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(tasks);
    await waitFor(() => expect(tasks.getAttribute("aria-checked")).toBe("true"));
    expect(fetch.mock.calls[1][0]).toBe("/api/devices/d%201/rights");
    expect(fetch.mock.calls[1][1].method).toBe("PUT");
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ right: "tasks:read", enabled: true });
  });

  it("warns beside the switch that session text can hold passwords", async () => {
    const all = [...rights(false), { right: "sessions:content", on: false }];
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => reply({ rights: all })));
    const name = "Read what is written in your coding sessions";
    const page = render(<DeviceRights deviceId="d1" />);
    const warned = async () => {
      const id = (await screen.findByRole("switch", { name })).getAttribute("aria-describedby");
      expect(document.getElementById(id ?? "")?.textContent).toBe(
        "Shows what you and your agents wrote. That can include passwords.",
      );
      expect(screen.getByRole("switch", { name: "See your tasks" }).getAttribute("aria-describedby")).toBeNull();
    };
    await warned();
    page.unmount();
    render(<PairingRights chosen={[]} onChange={() => {}} />);
    await warned();
  });

  it("warns about full commands, and does not offer them while pairing", async () => {
    const all = [...rights(false), { right: "sessions:steps", on: false }];
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => reply({ rights: all })));
    const name = "See full commands and their output";
    const page = render(<DeviceRights deviceId="d1" />);
    const id = (await screen.findByRole("switch", { name })).getAttribute("aria-describedby");
    expect(document.getElementById(id ?? "")?.textContent).toBe(
      "Shows full commands and what they printed. That often includes passwords and keys. " +
        "Works only together with reading your coding sessions.",
    );
    page.unmount();
    render(<PairingRights chosen={[]} onChange={() => {}} />);
    expect(screen.queryByRole("switch", { name })).toBeNull();
  });

  it("says so when a change is not saved, and keeps the switch as it was", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockImplementationOnce(() => reply({ rights: rights(false) }))
        .mockImplementationOnce(() => reply({}, false)),
    );
    render(<DeviceRights deviceId="d1" />);
    const tasks = await screen.findByRole("switch", { name: "See your tasks" });
    fireEvent.click(tasks);
    expect((await screen.findByRole("alert")).textContent).toContain("Could not save");
    expect(tasks.getAttribute("aria-checked")).toBe("false");
  });

  it("drops the load error once a later reread works", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockImplementationOnce(() => reply({}, false))
        .mockImplementation(() => reply({ rights: rights(false) })),
    );
    render(<DeviceRights deviceId="d1" />);
    expect((await screen.findByRole("alert")).textContent).toContain("Could not load");
    fireEvent(window, new Event(DEVICES_CHANGED));
    await screen.findByRole("switch", { name: "See your tasks" });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps a late answer for another device off the screen", async () => {
    let finish: (v: unknown) => void = () => {};
    const answer = (on: boolean) => ({
      ok: true,
      json: async () => ({ rights: [{ right: "tasks:read", on }] }),
    });
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      if (init?.method === "PUT") return new Promise((r) => (finish = r));
      return Promise.resolve(answer(url.includes("dev-b")));
    }));
    const { rerender } = render(<DeviceRights deviceId="dev-a" />);
    fireEvent.click(await screen.findByRole("switch"));
    rerender(<DeviceRights deviceId="dev-b" />);
    await waitFor(() => expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "true"));
    await act(async () => finish(answer(false)));
    expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("switch")).not.toBeDisabled();
  });

  it("keeps a late save from an earlier visit off the screen", async () => {
    const saves: ((v: unknown) => void)[] = [];
    const answer = (on: boolean) => ({
      ok: true,
      json: async () => ({ rights: [{ right: "tasks:read", on }] }),
    });
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) => {
      if (init?.method === "PUT") return new Promise((r) => saves.push(r));
      return Promise.resolve(answer(false));
    }));
    const { rerender } = render(<DeviceRights deviceId="dev-a" />);
    fireEvent.click(await screen.findByRole("switch"));
    rerender(<DeviceRights deviceId="dev-b" />);
    rerender(<DeviceRights deviceId="dev-a" />);
    await waitFor(() => expect(screen.getByRole("switch")).not.toBeDisabled());
    fireEvent.click(screen.getByRole("switch"));
    expect(saves).toHaveLength(2);
    await act(async () => saves[0](answer(true)));
    expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "false");
    expect(screen.getByRole("switch")).toBeDisabled();
  });

  it("keeps a saved change when an earlier re-read answers late", async () => {
    let late: (v: unknown) => void = () => {};
    let gets = 0;
    const answer = (on: boolean) => ({
      ok: true,
      json: async () => ({ rights: [{ right: "tasks:read", on }] }),
    });
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) => {
      if (init?.method === "PUT") return Promise.resolve(answer(true));
      if (++gets === 2) return new Promise((r) => (late = r));
      return Promise.resolve(answer(false));
    }));
    render(<DeviceRights deviceId="dev-a" />);
    const tasks = await screen.findByRole("switch");
    act(() => void window.dispatchEvent(new Event(DEVICES_CHANGED)));
    fireEvent.click(tasks);
    await waitFor(() => expect(tasks).toHaveAttribute("aria-checked", "true"));
    await act(async () => late(answer(false)));
    expect(tasks).toHaveAttribute("aria-checked", "true");
  });
});
