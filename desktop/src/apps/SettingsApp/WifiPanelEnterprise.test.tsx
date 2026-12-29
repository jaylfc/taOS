import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { WifiPanel } from "./WifiPanel";

function json(obj: unknown, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

// tsk-57eepc: an 802.1X enterprise access point cannot join with a WPA pre-shared
// key, so the panel must withhold the Join button and say so. Kept in its own
// file so the baselined WifiPanel.test.tsx does not grow.
describe("WifiPanel enterprise networks", () => {
  afterEach(() => vi.restoreAllMocks());

  it("an enterprise access point shows no Join button and the not-supported text", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json({
        available: true,
        wifi_enabled: true,
        devices: [{ path: "/org/freedesktop/NetworkManager/Devices/1", iface: "wlan0", state: 100 }],
        access_points: [
          { ssid: "CorpWiFi", strength: 70, frequency: 5180, secured: true, active: false, key_mgmt: "enterprise" },
          { ssid: "HomeWiFi", strength: 60, frequency: 2437, secured: true, active: false, key_mgmt: "psk" },
        ],
      })
    );
    render(<WifiPanel />);
    await waitFor(() => {
      expect(screen.getByText("CorpWiFi")).toBeInTheDocument();
      expect(screen.getByText("HomeWiFi")).toBeInTheDocument();
    });
    expect(screen.getByText("Enterprise network, not supported yet")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Join CorpWiFi/i })).not.toBeInTheDocument();
    // The psk network still offers Join.
    expect(screen.getByRole("button", { name: /Join HomeWiFi/i })).toBeInTheDocument();
  });
});
