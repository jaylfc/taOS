import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DevicePairingHost } from "./DevicePairingHost";
import { useDevicePairingStore } from "@/stores/device-pairing-store";

const QR = `taos-pair:1:${"ab".repeat(32)}:${"s".repeat(43)}`;

const request = (over: Record<string, unknown> = {}) => ({
  id: "r1",
  display_name: "Slate",
  platform: "embedded",
  address: "192.0.2.7",
  verify_code: "123456",
  state: "waiting",
  expires_at: "2999-01-01T00:00:00+00:00",
  pair_method: "qr",
  qr_text: QR,
  pin: null,
  qr_unavailable_reason: null,
  ...over,
});

let active: unknown;
let decisions: { url: string; approve: boolean; closed?: boolean }[];
let failWith: string | null;

beforeEach(() => {
  active = null;
  decisions = [];
  failWith = null;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      const { approve, closed } = JSON.parse(String(init.body));
      decisions.push({ url, approve, ...(closed ? { closed } : {}) });
      if (failWith) return { ok: false, json: async () => ({ error: failWith }) };
      active = null;
      return { ok: true, json: async () => ({ status: approve ? "accepted" : "denied" }) };
    }
    return { ok: true, json: async () => ({ request: active }) };
  }));
});

afterEach(() => vi.unstubAllGlobals());

const event = () => act(() => useDevicePairingStore.getState().changed());

describe("DevicePairingHost", () => {
  it("opens by itself when a device asks, without answering anything", async () => {
    render(<DevicePairingHost />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(screen.queryByRole("dialog")).toBeNull();
    active = request();
    event();
    const dialog = await screen.findByRole("dialog", { name: "Add this device?" });
    expect(dialog.textContent).toContain("It calls itself “Slate”");
    expect(dialog.textContent).toContain("123456");
    expect(screen.getByRole("img", { name: /QR code/ })).toBeTruthy();
    expect(document.body.innerHTML).not.toContain("taos-pair");
    expect(document.activeElement).toBe(dialog);
    expect((screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true);
    expect(decisions).toEqual([]);
  });

  it("unlocks Approve after the scan and adds the device", async () => {
    active = request();
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    active = request({ state: "scanned", qr_text: null });
    event();
    await screen.findByText("Code scanned");
    expect(screen.queryByRole("img", { name: /QR code/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await screen.findByRole("heading", { name: "Device added" });
    expect(decisions).toEqual([{ url: "/api/devices/pair-requests/r1/decision", approve: true }]);
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it.each([
    ["Deny", "Request refused", false],
    ["Escape", "Pairing closed", true],
  ])("refuses on %s", async (how, title, closed) => {
    active = request();
    render(<DevicePairingHost />);
    const dialog = await screen.findByRole("dialog");
    if (how === "Escape") fireEvent.keyDown(dialog, { key: "Escape" });
    else fireEvent.click(screen.getByRole("button", { name: "Deny" }));
    await screen.findByRole("heading", { name: title });
    expect(decisions.map((d) => [d.approve, !!d.closed])).toEqual([[false, closed]]);
  });

  it("keeps the dialog and says why when the answer is refused", async () => {
    active = request({ state: "scanned", qr_text: null });
    failWith = "scan the QR code first";
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect((await screen.findByRole("alert")).textContent).toBe("scan the QR code first");
  });

  it("says where to open it when the QR may not be shown here", async () => {
    active = request({ qr_text: null, qr_unavailable_reason: "Open taOS somewhere safe." });
    render(<DevicePairingHost />);
    await screen.findByText("Open taOS somewhere safe.");
    expect(screen.queryByRole("img", { name: /QR code/ })).toBeNull();
  });

  it("shows a PIN to type, without the other code, and unlocks after it", async () => {
    active = request({ pair_method: "pin", qr_text: null, pin: "004217" });
    render(<DevicePairingHost />);
    const dialog = await screen.findByRole("dialog");
    expect(screen.getByTestId("pairing-pin").textContent).toBe("004217");
    expect(dialog.textContent).toContain("Type this PIN on Slate");
    expect(dialog.textContent).not.toContain("123456");
    expect(screen.queryByRole("img", { name: /QR code/ })).toBeNull();
    expect((screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true);
    active = request({ pair_method: "pin", qr_text: null, state: "scanned" });
    event();
    await screen.findByText("PIN entered. Allow Slate?");
    expect(screen.queryByTestId("pairing-pin")).toBeNull();
    expect((screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("shows the new code when the same device starts again", async () => {
    active = request();
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    active = null;
    event();
    await screen.findByRole("heading", { name: "This request has ended" });
    active = request({ id: "r2", display_name: "Slate again" });
    event();
    await screen.findByText("“Slate again”");
    expect(screen.queryByRole("heading", { name: "This request has ended" })).toBeNull();
  });

  it("says when the request ended and then shows the next", async () => {
    active = request();
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    active = request({ id: "r2", display_name: "Other", address: "192.0.2.8" });
    event();
    await screen.findByRole("heading", { name: "This request has ended" });
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await screen.findByText("“Other”");
    expect(decisions).toEqual([]);
  });
});
