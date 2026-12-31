import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { BluetoothPanel } from "./BluetoothPanel";
import { forgetComputers } from "@/lib/machines";

function json(obj: unknown, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("BluetoothPanel network names", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    forgetComputers();
  });

  it("shows Bluetooth of <machine> when name is known", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (url: string) => {
      const u = String(url);
      if (u === "/api/cluster/this-computer") {
        return json({ controller: { device_id: "c1", device_name: "Home Server", is_controller: true } });
      }
      return json({ available: true, adapters: [], devices: [] });
    });
    render(<BluetoothPanel />);
    await waitFor(() => expect(screen.getByText("Bluetooth of Home Server")).toBeInTheDocument());
  });

  it("says the controller when the name is not known", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ available: true, adapters: [], devices: [] }));
    render(<BluetoothPanel />);
    await waitFor(() => expect(screen.getByText("Bluetooth of the controller")).toBeInTheDocument());
  });

  it("keeps plain heading on the local console", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (url: string) => {
      const u = String(url);
      if (u === "/api/cluster/this-computer") {
        return json({ device_id: "c1", device_name: "Home Server", controller: { device_id: "c1", device_name: "Home Server", is_controller: true } });
      }
      return json({ available: true, adapters: [], devices: [] });
    });
    render(<BluetoothPanel />);
    await waitFor(() => expect(screen.getByText("Bluetooth")).toBeInTheDocument());
    expect(screen.queryByText(/Bluetooth of/)).not.toBeInTheDocument();
  });
});
