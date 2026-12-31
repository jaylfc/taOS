/** A controller slower than the next poll is still heard, and a read that only
 *  failed does not throw its answer away. */
import { StrictMode } from "react";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { BluetoothPanel } from "./BluetoothPanel";
import { StorageSection } from "./StorageSection";
import { WifiPanel } from "./WifiPanel";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

/** The first read is answered by hand, later ones as `later` says. */
function firstHeld(later: () => Promise<Response>) {
  let calls = 0;
  let answer: (r: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn(() => (calls++ ? later() : new Promise<Response>((done) => { answer = done; }))));
  return (body: unknown) => act(async () => { answer(json(body)); });
}
const never = () => new Promise<Response>(() => {});

it.each([
  ["Bluetooth", <BluetoothPanel />, { available: true, adapters: [], devices: [] }, "No Bluetooth adapter found."],
  ["Wi-Fi", <WifiPanel />, { available: true, wifi_enabled: true, access_points: [], devices: [] }, "Wi-Fi"],
])("%s: shows an answer that took longer than a poll", async (_, panel, body, words) => {
  vi.useFakeTimers();
  const first = firstHeld(never);
  render(panel);
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  await first(body);
  if (words === "Wi-Fi") expect(screen.getByRole("switch", { name: "Wi-Fi" })).toBeChecked();
  else expect(screen.getByText(words)).toBeInTheDocument();
});

it("a failed read does not void an earlier good one (Storage)", async () => {
  const first = firstHeld(() => Promise.resolve(json({}, 500)));
  render(<StrictMode><StorageSection /></StrictMode>);
  await act(async () => {});
  await first({ storage: [] });
  expect(screen.getByText("Nothing is stored yet.")).toBeInTheDocument();
});

it("Wi-Fi: a check asked before Disconnect does not bring back what it saw", async () => {
  vi.useFakeTimers();
  const state = (ssid: string) => ({ available: true, wifi_enabled: true, devices: [{ path: "/d", iface: "wlan0", state: 100 }],
    access_points: [{ ssid, strength: 70, frequency: 2412, secured: true, active: true, iface: "wlan0" }] });
  let reads = 0;
  let late: (r: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
    if (String(input) !== "/api/hardware/wifi") return Promise.resolve(json({}));
    reads += 1;
    if (reads === 1) return Promise.resolve(json(state("Home")));
    if (reads === 2) return new Promise<Response>((done) => { late = done; });
    return never();
  }));
  render(<WifiPanel />);
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  fireEvent.click(screen.getByRole("button", { name: /Disconnect from Home/i }));
  fireEvent.click(screen.getByRole("button", { name: "Disconnect" }));
  await act(() => vi.advanceTimersByTimeAsync(0));
  await act(async () => { late(json(state("Ghost"))); });
  expect(screen.queryByText("Ghost")).toBeNull();
});
