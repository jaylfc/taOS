import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
    expect(screen.getByRole("switch").getAttribute("aria-checked")).toBe("false");
  });
});
