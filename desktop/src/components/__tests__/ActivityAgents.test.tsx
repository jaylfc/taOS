import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ActivityAgents } from "../ActivityAgents";

const reply = (body: unknown, ok = true) =>
  Promise.resolve({ ok, status: ok ? 200 : 500, json: () => Promise.resolve(body) });
const ann = { canonical_id: "a/1", name: "Ann", shown: false };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ActivityAgents", () => {
  it("asks for the agents only when opened, and saves one switch", async () => {
    const fetch = vi
      .fn()
      .mockImplementationOnce(() => reply({ agents: [ann, { ...ann, canonical_id: "b", name: "Ben" }] }))
      .mockImplementationOnce(() => reply({ ...ann, shown: true }));
    vi.stubGlobal("fetch", fetch);
    render(<ActivityAgents />);
    expect(fetch).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Agents shown at work with each other" }));
    const one = await screen.findByRole("switch", { name: "Show Ann" });
    expect(one.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(one);
    await waitFor(() => expect(one.getAttribute("aria-checked")).toBe("true"));
    expect(screen.getByRole("switch", { name: "Show Ben" }).getAttribute("aria-checked")).toBe("false");
    expect(fetch.mock.calls[1][0]).toBe("/api/activity/agents/a%2F1");
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ shown: true });
  });

  it("keeps the switch as it was when saving fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockImplementationOnce(() => reply({ agents: [ann] }))
        .mockImplementationOnce(() => reply({}, false)),
    );
    render(<ActivityAgents />);
    fireEvent.click(screen.getByRole("button"));
    fireEvent.click(await screen.findByRole("switch", { name: "Show Ann" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Could not save");
    expect(screen.getByRole("switch", { name: "Show Ann" }).getAttribute("aria-checked")).toBe("false");
  });

  it("does not let an older list overwrite a saved switch", async () => {
    let late: (v: unknown) => void = () => {};
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockImplementationOnce(() => reply({ agents: [ann] }))
        .mockImplementationOnce(() => new Promise((resolve) => (late = resolve)))
        .mockImplementationOnce(() => reply({ ...ann, shown: true })),
    );
    render(<ActivityAgents />);
    const open = screen.getByRole("button", { name: "Agents shown at work with each other" });
    fireEvent.click(open);
    await screen.findByRole("switch", { name: "Show Ann" });
    fireEvent.click(open);
    fireEvent.click(open); // asks again, and the answer is slow
    const one = screen.getByRole("switch", { name: "Show Ann" });
    fireEvent.click(one);
    await waitFor(() => expect(one.getAttribute("aria-checked")).toBe("true"));
    await act(async () => late(await reply({ agents: [ann] })));
    expect(one.getAttribute("aria-checked")).toBe("true");
  });

  it("switches all that differ, one after the other", async () => {
    const list = [ann, { ...ann, canonical_id: "b", name: "Ben", shown: true }, { ...ann, canonical_id: "c", name: "Cat" }];
    const waiting: (() => void)[] = [];
    const fetch = vi.fn((url: string, init?: RequestInit) => {
      if (!init) return reply({ agents: list });
      const id = decodeURIComponent(url.split("/").pop()!);
      return new Promise((resolve) =>
        waiting.push(async () => resolve(await reply({ ...list.find((a) => a.canonical_id === id), shown: true }))),
      );
    });
    vi.stubGlobal("fetch", fetch);
    render(<ActivityAgents />);
    fireEvent.click(screen.getByRole("button"));
    const all = await screen.findByRole("switch", { name: "Show all agents" });
    expect(all.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(all);
    expect(fetch).toHaveBeenCalledTimes(2); // the second PUT waits for the first
    await act(async () => waiting[0]!());
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3));
    await act(async () => waiting[1]!());
    await waitFor(() => expect(all.getAttribute("aria-checked")).toBe("true"));
    expect(fetch.mock.calls.slice(1).map((c) => c[0])).toEqual(["/api/activity/agents/a%2F1", "/api/activity/agents/c"]);
  });

  it("stops switching all at the first failure", async () => {
    const list = [ann, { ...ann, canonical_id: "b", name: "Ben" }, { ...ann, canonical_id: "c", name: "Cat" }];
    const fetch = vi
      .fn()
      .mockImplementationOnce(() => reply({ agents: list }))
      .mockImplementationOnce(() => reply({ ...ann, shown: true }))
      .mockImplementationOnce(() => reply({}, false));
    vi.stubGlobal("fetch", fetch);
    render(<ActivityAgents />);
    fireEvent.click(screen.getByRole("button"));
    fireEvent.click(await screen.findByRole("switch", { name: "Show all agents" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Could not save");
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(screen.getByRole("switch", { name: "Show Ann" }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("switch", { name: "Show all agents" }).getAttribute("aria-checked")).toBe("false");
  });
});
