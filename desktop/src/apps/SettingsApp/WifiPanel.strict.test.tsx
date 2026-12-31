/** The Wi-Fi page mounted twice, as React's strict mode does: every request still goes out once. */
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, act, within } from "@testing-library/react";
import { WifiPanel } from "./WifiPanel";
import { StrictMode } from "react";

function json(obj: unknown, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

// Whose Wi-Fi it is stands in WifiPanel.names.test.tsx; here every request is one of the Wi-Fi itself.
vi.mock("@/lib/machines", async (original) => ({
  ...(await original<typeof import("@/lib/machines")>()),
  useComputers: () => ({ here: null, controller: null }),
}));

const answer = (word: string) => act(async () => { fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: word })); });

describe("WifiPanel StrictMode", () => {
  afterEach(() => vi.restoreAllMocks());

  it("loads access points even when mounted remounts under StrictMode", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json({
        available: true,
        wifi_enabled: true,
        access_points: [
          { ssid: "TestNetwork", strength: 75, frequency: 2437, secured: true, active: true },
        ],
      })
    );
    render(<StrictMode><WifiPanel /></StrictMode>);
    await waitFor(() => {
      expect(screen.getByText("TestNetwork")).toBeInTheDocument();
    });
  });

  it("StrictMode double mount does not double-POST on toggle", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    fetchSpy
      .mockResolvedValueOnce(json({ available: true, wifi_enabled: true, devices: [], access_points: [] }))
      .mockResolvedValueOnce(json({ available: true, wifi_enabled: true, devices: [], access_points: [] }))
      .mockResolvedValueOnce(json({ ok: true, wifi_enabled: false }))
      .mockResolvedValueOnce(json({ available: true, wifi_enabled: false, devices: [], access_points: [] }));
    render(<StrictMode><WifiPanel /></StrictMode>);
    await waitFor(() => expect(screen.getByRole("switch", { name: "Wi-Fi" })).toBeChecked());
    const toggle = screen.getByRole("switch", { name: "Wi-Fi" });
    await act(async () => {
      fireEvent.click(toggle);
    });
    await answer("Turn off");
    const toggleCalls = fetchSpy.mock.calls.filter(call => call[0] === "/api/hardware/wifi/enabled");
    expect(toggleCalls.length).toBe(1);
  });

  it("StrictMode double mount does not double-POST on disconnect", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    fetchSpy
      .mockResolvedValueOnce(json({ available: true, wifi_enabled: true, devices: [{ path: "/org/freedesktop/NetworkManager/Devices/1", iface: "wlan0", state: 100 }], access_points: [{ ssid: "TestNet", strength: 50, frequency: 2412, secured: true, active: true }] }))
      .mockResolvedValueOnce(json({ available: true, wifi_enabled: true, devices: [{ path: "/org/freedesktop/NetworkManager/Devices/1", iface: "wlan0", state: 100 }], access_points: [{ ssid: "TestNet", strength: 50, frequency: 2412, secured: true, active: true }] }))
      .mockResolvedValueOnce(json({ ok: true }))
      .mockResolvedValueOnce(json({ available: true, wifi_enabled: true, devices: [], access_points: [] }));
    render(<StrictMode><WifiPanel /></StrictMode>);
    await waitFor(() => expect(screen.getByText("TestNet")).toBeInTheDocument());
    const disconnectBtn = screen.getByRole("button", { name: /Disconnect from TestNet/i });
    await act(async () => {
      fireEvent.click(disconnectBtn);
    });
    await answer("Disconnect");
    const disconnectCalls = fetchSpy.mock.calls.filter(call => call[0] === "/api/hardware/wifi/disconnect");
    expect(disconnectCalls.length).toBe(1);
  });

  it("StrictMode double mount does not double-POST on connect", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    fetchSpy
      .mockResolvedValueOnce(json({ available: true, wifi_enabled: true, devices: [], access_points: [{ ssid: "TestNet", strength: 50, frequency: 2412, secured: true, active: false }] }))
      .mockResolvedValueOnce(json({ available: true, wifi_enabled: true, devices: [], access_points: [{ ssid: "TestNet", strength: 50, frequency: 2412, secured: true, active: false }] }))
      .mockResolvedValueOnce(json({ ok: true }))
      .mockResolvedValueOnce(json({ available: true, wifi_enabled: true, devices: [], access_points: [{ ssid: "TestNet", strength: 50, frequency: 2412, secured: true, active: true }] }));
    render(<StrictMode><WifiPanel /></StrictMode>);
    await waitFor(() => expect(screen.getByText("TestNet")).toBeInTheDocument());
    const joinBtn = screen.getByRole("button", { name: /Join TestNet \(secured\)/i });
    await act(async () => {
      fireEvent.click(joinBtn);
    });
    await waitFor(() => expect(screen.getByLabelText("Password for TestNet")).toBeInTheDocument());
    await act(async () => {
      const input = screen.getByLabelText("Password for TestNet");
      fireEvent.change(input, { target: { value: "secret" } });
      fireEvent.keyDown(input, { key: "Enter" });
    });
    const connectCalls = fetchSpy.mock.calls.filter(call => call[0] === "/api/hardware/wifi/connect");
    expect(connectCalls.length).toBe(1);
  });

  it("StrictMode: first-effect GET resolves last; stale response is ignored", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    let resolveStale: (() => void) | undefined;
    const staleResponse = new Promise<Response>((resolve) => {
      resolveStale = () => resolve(
        json({
          available: true,
          wifi_enabled: true,
          devices: [{ path: "/org/freedesktop/NetworkManager/Devices/1", iface: "wlan0", state: 100 }],
          access_points: [{ ssid: "StaleNet", strength: 99, frequency: 2412, secured: false, active: true, iface: "wlan0" }],
        }),
      );
    });
    const currentObj = {
      available: true,
      wifi_enabled: true,
      devices: [{ path: "/org/freedesktop/NetworkManager/Devices/1", iface: "wlan0", state: 100 }],
      access_points: [
        { ssid: "ConnectedNet", strength: 80, frequency: 2437, secured: true, active: true },
        { ssid: "OpenNet", strength: 60, frequency: 2462, secured: false, active: false },
      ],
    };
    let calls = 0;
    fetchSpy.mockImplementation(async (url: string) => {
      calls += 1;
      if (calls === 1) {
        // First effect's GET resolves last.
        return staleResponse;
      }
      return json(currentObj);
    });

    render(<StrictMode><WifiPanel /></StrictMode>);
    // Second effect's GET resolves first: ConnectedNet is shown.
    await waitFor(() => expect(screen.getByText("ConnectedNet")).toBeInTheDocument());
    // First effect's GET eventually resolves but must not replace with StaleNet.
    resolveStale!();
    await waitFor(() => expect(screen.getByText("ConnectedNet")).toBeInTheDocument());
    expect(screen.queryByText("StaleNet")).not.toBeInTheDocument();
  });
});
describe("WifiPanel disconnect iface", () => {
  afterEach(() => vi.restoreAllMocks());

  it("two devices, active AP iface wlan1; Disconnect POSTs {iface: wlan1} and UI shows inactive state", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const response = {
      available: true,
      wifi_enabled: true,
      devices: [
        { path: "/org/freedesktop/NetworkManager/Devices/1", iface: "wlan0", state: 100 },
        { path: "/org/freedesktop/NetworkManager/Devices/2", iface: "wlan1", state: 100 },
      ],
      access_points: [
        { ssid: "ConnectedNet", strength: 80, frequency: 2437, secured: true, active: true, iface: "wlan1" },
      ],
    };
    fetchSpy
      .mockResolvedValueOnce(json(response))
      .mockResolvedValueOnce(json({ ok: true }))
      .mockResolvedValueOnce(json({ ...response, access_points: response.access_points.map((ap: any) => ({ ...ap, active: false })) }));
    render(<WifiPanel />);
    await waitFor(() => expect(screen.getByText("ConnectedNet")).toBeInTheDocument());
    expect(screen.getByText("Connected")).toBeInTheDocument();
    const disconnectBtn = screen.getByRole("button", { name: /Disconnect from ConnectedNet/i });
    await act(async () => {
      fireEvent.click(disconnectBtn);
    });
    await answer("Disconnect");
    expect(fetchSpy).toHaveBeenCalledTimes(3);
    const [, disconnectCall] = fetchSpy.mock.calls;
    expect(disconnectCall[0]).toBe("/api/hardware/wifi/disconnect");
    expect(JSON.parse(disconnectCall[1]?.body as string)).toEqual({ iface: "wlan1" });
    // Assert reloaded inactive state: "Connected" badge gone, signal strength still shown
    await waitFor(() => expect(screen.queryByText("Connected")).not.toBeInTheDocument());
    expect(screen.getByText("80%")).toBeInTheDocument();
  });
});
