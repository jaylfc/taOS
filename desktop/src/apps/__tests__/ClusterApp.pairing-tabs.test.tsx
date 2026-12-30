import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ClusterApp } from "../ClusterApp";

const answer = (body: unknown) => ({ ok: true, status: 200, json: async () => body });
const SESSION = { session: "s1", code: "123456", board_id: "b1", name: "Kitchen board" };
let start: () => unknown;
const calls = vi.fn();

beforeEach(() => {
  calls.mockReset();
  start = () => answer(SESSION);
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    calls(url, init?.body);
    if (url.startsWith("/api/cluster/ble/scan")) return answer({ devices: [{ address: "aa", name: "Kitchen board", rssi: -50, pairable: true }] });
    if (url === "/api/cluster/ble/pair/start") return start();
    return answer([]);
  });
});
afterEach(() => vi.unstubAllGlobals());

const tab = (name: RegExp) => fireEvent.mouseDown(screen.getByRole("tab", { name }), { button: 0 });

async function beginPairing() {
  render(<ClusterApp windowId="w" />);
  fireEvent.click((await screen.findAllByRole("button", { name: "Add a device" }))[0]!);
  tab(/Bluetooth/);
  fireEvent.click(await screen.findByRole("button", { name: "Search" }));
  fireEvent.click(await screen.findByRole("button", { name: "Pair with Kitchen board" }));
}

describe("Cluster: pairing and the two tabs of the dialog", () => {
  it("keeps an open pairing while the other tab is looked at, and ends it on closing", async () => {
    await beginPairing();
    await screen.findByLabelText("Pairing code 1 2 3 4 5 6");
    tab(/Worker/);
    expect(screen.queryByLabelText("Pairing code 1 2 3 4 5 6")).toBeNull();
    tab(/Bluetooth/);
    expect(screen.getByLabelText("Pairing code 1 2 3 4 5 6")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls).toHaveBeenCalledWith("/api/cluster/ble/pair/cancel", JSON.stringify({ session: "s1" }));
  });

  it("can be closed after the tab was changed while a pairing began", async () => {
    let finish: (v: unknown) => void = () => {};
    start = () => new Promise((done) => { finish = done; });
    await beginPairing();
    tab(/Worker/);
    await act(async () => finish(answer(SESSION)));
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});
