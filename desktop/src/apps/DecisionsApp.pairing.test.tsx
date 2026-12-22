/** A pairing request shows what the device may do before it is approved. */
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DecisionsApp } from "./DecisionsApp";

const request = {
  id: "dec-p",
  from_agent: "system",
  type: "approve_deny",
  question: "Pair a new device?",
  options: [],
  priority: "normal",
  status: "pending",
  created_at: 1_800_000_000,
  metadata: { kind: "device_pairing", pair_request_id: "p1" },
};

async function open() {
  const fetch = vi.fn().mockImplementation((url: string) =>
    Promise.resolve({
      ok: true,
      status: 200,
      json: async () =>
        url === "/api/decisions?status=pending"
          ? [request]
          : url.startsWith("/api/agents/auth-requests")
            ? { requests: [] }
            : [],
    }),
  );
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal(
    "EventSource",
    vi.fn().mockImplementation(function () {
      return { addEventListener() {}, removeEventListener() {}, close() {} };
    }),
  );
  render(<DecisionsApp windowId="w1" />);
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
  return async () => {
    fireEvent.click(screen.getByRole("button", { name: /approve/i }));
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    const post = fetch.mock.calls.find((c) => c[1]?.method === "POST");
    return JSON.parse(post![1].body);
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("approving a pairing request", () => {
  it("shows the rights, both extras off, and Approve alone asks for none", async () => {
    const approve = await open();
    expect(screen.getByText(/see your agents and answer questions/i)).toBeTruthy();
    for (const name of ["See your coding sessions", "See your tasks"]) {
      expect(screen.getByRole("switch", { name }).getAttribute("aria-checked")).toBe("false");
    }
    expect(await approve()).toEqual({ value: "approve" });
  });

  it("sends only the right that was switched on", async () => {
    const approve = await open();
    fireEvent.click(screen.getByRole("switch", { name: "See your tasks" }));
    expect(await approve()).toEqual({ value: "approve", device_rights: ["tasks:read"] });
  });
});
