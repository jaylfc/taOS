import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DevicePairingHost } from "./DevicePairingHost";
import { useDevicePairingStore } from "@/stores/device-pairing-store";

const QR = `taos-pair:1:${"ab".repeat(32)}:${"s".repeat(43)}`;

const request = (over: Record<string, unknown> = {}) => ({
  id: "r1",
  ref: "f1",
  display_name: "Slate",
  platform: "embedded",
  address: "192.0.2.7",
  verify_code: "123456",
  state: "waiting",
  expires_at: "2999-01-01T00:00:00+00:00",
  pair_method: "qr",
  qr_text: QR,
  pin: null,
  ask_rights: ["sessions:read", "tasks:read"],
  secure_port: null,
  qr_unavailable_reason: null,
  ...over,
});

let active: unknown;
let decisions: { url: string; approve: boolean; closed?: boolean; device_rights?: string[] }[];
let failWith: string | null;

beforeEach(() => {
  active = null;
  decisions = [];
  failWith = null;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      const body = JSON.parse(String(init.body));
      const { approve } = body;
      decisions.push({ url, ...body });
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
    // the code the device made is not shown: the scan is the proof
    expect(dialog.textContent).not.toContain("123456");
    expect(screen.queryByRole("switch")).toBeNull();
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
    active = request({ expires_at: new Date(Date.now() + 250).toISOString() });
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    active = null;
    await screen.findByRole("heading", { name: "This request has ended" }, { timeout: 2000 });
    active = request({ id: "r2", display_name: "Slate again" });
    event();
    await screen.findByText("“Slate again”");
    expect(screen.queryByRole("heading", { name: "This request has ended" })).toBeNull();
  });

  it("offers the two rights after the scan, both off, and sends those switched on", async () => {
    active = request({ state: "scanned", qr_text: null });
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    const sessions = screen.getByRole("switch", { name: "See your coding sessions" });
    const tasks = screen.getByRole("switch", { name: "See your tasks" });
    expect([sessions, tasks].map((s) => s.getAttribute("aria-checked"))).toEqual(["false", "false"]);
    fireEvent.click(tasks);
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await screen.findByRole("heading", { name: "Device added" });
    expect(decisions.map((d) => d.device_rights)).toEqual([["tasks:read"]]);
  });

  it("shows no switches when the controller does not offer them", async () => {
    active = request({ state: "scanned", qr_text: null, ask_rights: undefined });
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    expect(screen.queryByRole("switch")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await screen.findByRole("heading", { name: "Device added" });
    expect(decisions.map((d) => d.device_rights)).toEqual([undefined]);
  });

  it("offers the secure page when the controller has one", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { hostname: "taos.local", pathname: "/desktop/", search: "", assign });
    active = request({ qr_text: null, qr_unavailable_reason: "Elsewhere.", secure_port: 6974 });
    render(<DevicePairingHost />);
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).not.toContain("Elsewhere.");
    expect(dialog.textContent).toContain("certificate");
    fireEvent.click(screen.getByRole("button", { name: "Open the secure page" }));
    expect(assign).toHaveBeenCalledWith("https://taos.local:6974/desktop/");
  });

  it("keeps the request's toast away while open and after it", async () => {
    active = request();
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    expect(useDevicePairingStore.getState().open).toBe("f1");
    fireEvent.click(screen.getByRole("button", { name: "Deny" }));
    await screen.findByRole("heading", { name: "Request refused" });
    expect(useDevicePairingStore.getState().gone).toContain("f1");
  });

  it("says when the codes ran out, with one button that answers nothing", async () => {
    active = request({ state: "locked", qr_text: null });
    render(<DevicePairingHost />);
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("Too many wrong tries. Start again on the device.");
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Done"]);
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    event(); // still open on the controller, but seen
    await act(async () => {});
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(decisions).toEqual([]);
  });

  const soon = () => new Date(Date.now() + 250).toISOString();

  it("says so when the time ran out, without any event", async () => {
    active = request({ expires_at: soon() });
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    await screen.findByRole("heading", { name: "This request has ended" }, { timeout: 2000 });
    expect(decisions).toEqual([]);
  });

  it("shows the next request quietly when this one was answered elsewhere", async () => {
    active = request();
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    active = request({ id: "r2", display_name: "Other", address: "192.0.2.8" });
    event();
    await screen.findByText("“Other”");
    expect(screen.queryByRole("heading", { name: "This request has ended" })).toBeNull();
    expect(decisions).toEqual([]);
  });

  it.each(["Approve", "Deny", "Escape"])(
    "of two open pages only the one that pressed %s shows a result",
    async (how) => {
      active = request({ state: "scanned", qr_text: null });
      render(<><DevicePairingHost /><DevicePairingHost /></>);
      await waitFor(() => expect(screen.getAllByRole("dialog")).toHaveLength(2));
      const [here] = screen.getAllByRole("dialog");
      if (how === "Escape") fireEvent.keyDown(here!, { key: "Escape" });
      else fireEvent.click(screen.getAllByRole("button", { name: how })[0]!);
      await screen.findByRole("button", { name: "Done" });
      event(); // "ended" reaches both
      await waitFor(() => expect(screen.getAllByRole("dialog")).toHaveLength(1));
      expect(screen.getByRole("button", { name: "Done" })).toBeTruthy();
      expect(screen.queryByRole("alert")).toBeNull();
      expect(decisions).toHaveLength(1);
    },
  );

  it("closes quietly when the other place answered a moment earlier", async () => {
    active = request({ state: "scanned", qr_text: null });
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    failWith = "this request has ended";
    active = null;
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("asks again when the page is shown again", async () => {
    render(<DevicePairingHost />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    active = request(); // no event reached this page
    fireEvent(document, new Event("visibilitychange"));
    await screen.findByRole("dialog");
  });

  it("keeps Shift+Tab inside when the dialog has just opened", async () => {
    active = request();
    render(<DevicePairingHost />);
    const dialog = await screen.findByRole("dialog");
    expect(document.activeElement).toBe(dialog);
    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(dialog.contains(document.activeElement)).toBe(true);
    expect(document.activeElement).not.toBe(dialog);
  });

  it("keeps the focus in the dialog when the result replaces the buttons", async () => {
    active = request();
    render(<DevicePairingHost />);
    const dialog = await screen.findByRole("dialog");
    const deny = screen.getByRole("button", { name: "Deny" });
    deny.focus();
    fireEvent.click(deny);
    await screen.findByRole("heading", { name: "Request refused" });
    expect(dialog.contains(document.activeElement)).toBe(true);
  });

  it("has a visible Close that only closes", async () => {
    active = request();
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await screen.findByRole("heading", { name: "Pairing closed" });
    expect(decisions.map((d) => [d.approve, d.closed])).toEqual([[false, true]]);
  });

  it("finds a new request by itself, on a page that pressed nothing", async () => {
    vi.useFakeTimers();
    try {
      render(<DevicePairingHost />);
      await act(() => vi.advanceTimersByTimeAsync(10));
      active = request(); // made while muted: no event is ever sent for it
      await act(() => vi.advanceTimersByTimeAsync(31_000));
      expect(screen.getByRole("dialog")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("still unlocks when every answer is slower than the poll", async () => {
    vi.useFakeTimers();
    try {
      active = request();
      vi.stubGlobal("fetch", vi.fn(() => {
        const now = active;
        return new Promise((done) =>
          setTimeout(() => done({ ok: true, json: async () => ({ request: now }) }), 4000));
      }));
      render(<DevicePairingHost />);
      await act(() => vi.advanceTimersByTimeAsync(4100));
      active = request({ state: "scanned", qr_text: null });
      await act(() => vi.advanceTimersByTimeAsync(15_000));
      const approve = screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement;
      expect(approve.disabled).toBe(false);
    } finally {
      vi.useRealTimers();
    }
  });

  it("never answers a request that is not on screen yet", async () => {
    let serve: () => void = () => {};
    render(<DevicePairingHost />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    active = request();
    event();
    await screen.findByRole("dialog");
    const deny = screen.getByRole("button", { name: "Deny" });
    const answer = vi.mocked(fetch).getMockImplementation()!;
    vi.mocked(fetch).mockImplementationOnce((url, init) =>
      new Promise((done) => (serve = () => done(answer(url, init) as never))));
    active = request({ id: "r2", ref: "f2", display_name: "Other", address: "192.0.2.8" });
    event();
    const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    env.IS_REACT_ACT_ENVIRONMENT = false;
    try {
      serve();
      for (let i = 0; i < 20; i++) await Promise.resolve(); // held, not yet drawn
      expect(screen.getByRole("dialog").textContent).toContain("Slate");
      deny.click();
    } finally {
      env.IS_REACT_ACT_ENVIRONMENT = true;
    }
    await screen.findByText("“Other”");
    expect(decisions.filter((d) => String(d.url).includes("/r2/"))).toEqual([]);
  });

  /** A fetch that only ends when its caller gives up on it. */
  const hang = (_url: unknown, init?: RequestInit) =>
    new Promise<never>((_done, fail) =>
      init?.signal?.addEventListener("abort", () => fail(new Error("aborted"))));

  it("gives the buttons back when an answer hangs, and does not send it again", async () => {
    active = request({ state: "scanned", qr_text: null });
    render(<DevicePairingHost />);
    await screen.findByRole("dialog");
    vi.useFakeTimers();
    try {
      vi.mocked(fetch).mockImplementationOnce(hang as never);
      const approve = screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement;
      fireEvent.click(approve);
      expect(approve.disabled).toBe(true);
      await act(() => vi.advanceTimersByTimeAsync(16_000));
      expect(approve.disabled).toBe(false);
      expect(screen.getByRole("alert").textContent).toContain("could not be reached");
      const calls = vi.mocked(fetch).mock.calls.map(([u]) => String(u));
      const sent = calls.findIndex((u) => u.endsWith("/decision"));
      expect(calls.filter((u) => u.endsWith("/decision"))).toHaveLength(1);
      expect(calls.slice(sent + 1).some((u) => u.endsWith("/active"))).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("asks afresh at once when an event arrives while a question hangs", async () => {
    vi.mocked(fetch).mockImplementationOnce(hang as never);
    render(<DevicePairingHost />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    active = request();
    event();
    await screen.findByRole("dialog", {}, { timeout: 1000 });
  });
});

