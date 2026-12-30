import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { SignedInDevices } from "./SignedInDevices";

function jsonResponse(obj: unknown, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const DEVICES = [
  {
    id: "dev-phone",
    name: "Pixel",
    kind: "device",
    signed_in_since: "2025-12-01T00:00:00Z",
    last_sign_in: "2025-12-28T12:00:00Z",
    active: false,
  },
  {
    id: "dev-pc",
    name: "Deskbox",
    kind: "worker",
    signed_in_since: "2025-11-01T00:00:00Z",
    last_sign_in: null,
    active: true,
  },
];

function mockFetch(impl: (input: RequestInfo | URL, init?: RequestInit) => Response | Promise<Response>) {
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => Promise.resolve(impl(input, init)));
}

afterEach(() => vi.restoreAllMocks());

describe("SignedInDevices", () => {
  it("renders rows with time words and worker note", async () => {
    mockFetch((input) => {
      const url = String(input);
      if (url.includes("/api/cluster/this-computer")) return new Response(null, { status: 404 });
      if (url.includes("/api/settings/signed-in-devices")) return jsonResponse({ devices: DEVICES });
      return new Response(null, { status: 404 });
    });
    // The day and the month's name are those of the computer the test runs on.
    const used = new Date(DEVICES[0].last_sign_in!);
    const month = new Intl.DateTimeFormat(undefined, { month: "long" }).format(used);
    render(<SignedInDevices />);
    expect(await screen.findByText("Pixel")).toBeInTheDocument();
    expect(screen.getByText("Deskbox")).toBeInTheDocument();
    expect(screen.getByText(`Last used on ${used.getDate()} ${month}`)).toBeInTheDocument();
    expect(screen.getByText("Signed in now")).toBeInTheDocument();
    expect(screen.getByText("Also works for your cluster")).toBeInTheDocument();
  });

  it("asks once before removing and sends one request for two presses", async () => {
    let deleteCalls = 0;
    mockFetch((input, init) => {
      const url = String(input);
      if (url.includes("/api/cluster/this-computer")) return new Response(null, { status: 404 });
      if (url.includes("/api/settings/signed-in-devices") && (!init || !init.method || init.method === "GET")) {
        return jsonResponse({ devices: [DEVICES[0]] });
      }
      if (url.includes("/api/settings/signed-in-devices/") && init?.method === "DELETE") {
        deleteCalls += 1;
        return jsonResponse({ removed: true, unpaired: false, still_worker: false, key_kept: true });
      }
      return new Response(null, { status: 404 });
    });
    render(<SignedInDevices />);
    expect(await screen.findByText("Pixel")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove Pixel" }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    const dialogRemove = screen.getAllByRole("button", { name: "Remove" }).find((b) => b.closest("[role='dialog']"))!;
    fireEvent.click(dialogRemove);
    fireEvent.click(dialogRemove);
    await waitFor(() => expect(deleteCalls).toBe(1));
  });

  it("a retry of a removal whose answer got lost takes the row away", async () => {
    let deleteCalls = 0;
    mockFetch((input, init) => {
      if (init?.method === "DELETE") {
        deleteCalls += 1;
        if (deleteCalls === 1) return new Response(null, { status: 502 });
        return new Response(JSON.stringify({ error: "not_found", detail: "no such signed-in device" }), { status: 404, headers: { "Content-Type": "application/json" } });
      }
      if (String(input).includes("/api/settings/signed-in-devices")) return jsonResponse({ devices: [DEVICES[0]] });
      return new Response(null, { status: 404 });
    });
    render(<SignedInDevices />);
    fireEvent.click(await screen.findByRole("button", { name: "Remove Pixel" }));
    fireEvent.click((await screen.findAllByRole("button", { name: "Remove" })).find((b) => b.closest("[role='dialog']"))!);
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Pixel is signed out already.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove Pixel" })).not.toBeInTheDocument();
  });

  it("shows row error with Try again on failed removal and retries", async () => {
    let deleteCalls = 0;
    mockFetch((input, init) => {
      const url = String(input);
      if (url.includes("/api/cluster/this-computer")) return new Response(null, { status: 404 });
      if (url.includes("/api/settings/signed-in-devices") && (!init || !init.method || init.method === "GET")) {
        return jsonResponse({ devices: [DEVICES[0]] });
      }
      if (url.includes("/api/settings/signed-in-devices/") && init?.method === "DELETE") {
        deleteCalls += 1;
        if (deleteCalls === 1) return new Response(JSON.stringify({ error: "boom" }), { status: 500, headers: { "Content-Type": "application/json" } });
        return jsonResponse({ removed: true, unpaired: false, still_worker: false, key_kept: true });
      }
      return new Response(null, { status: 404 });
    });
    render(<SignedInDevices />);
    expect(await screen.findByText("Pixel")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove Pixel" }));
    const dialogRemove = (await screen.findAllByRole("button", { name: "Remove" })).find((b) => b.closest("[role='dialog']"))!;
    fireEvent.click(dialogRemove);
    expect(await screen.findByText("Try again")).toBeInTheDocument();
    // dialog closed
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(deleteCalls).toBe(2));
    await waitFor(() => expect(screen.queryByText("Pixel")).not.toBeInTheDocument());
    expect(await screen.findByText(/^Pixel is signed out\./)).toBeInTheDocument();
  });

  it("shows failed read and not empty state", async () => {
    mockFetch((input) => {
      const url = String(input);
      if (url.includes("/api/cluster/this-computer")) return new Response(null, { status: 404 });
      if (url.includes("/api/settings/signed-in-devices")) return new Response(null, { status: 500 });
      return new Response(null, { status: 404 });
    });
    render(<SignedInDevices />);
    expect(await screen.findByText("Could not read the signed-in devices.")).toBeInTheDocument();
    expect(screen.queryByText("No other device is signed in.")).not.toBeInTheDocument();
  });

  it("shows empty state", async () => {
    mockFetch((input) => {
      const url = String(input);
      if (url.includes("/api/cluster/this-computer")) return new Response(null, { status: 404 });
      if (url.includes("/api/settings/signed-in-devices")) return jsonResponse({ devices: [] });
      return new Response(null, { status: 404 });
    });
    render(<SignedInDevices />);
    expect(await screen.findByText("No other device is signed in.")).toBeInTheDocument();
    expect(screen.getByText("Pair a phone or computer and it signs you in to every app once.")).toBeInTheDocument();
  });

  it("leaves out a broken row, and says so when the whole answer is broken", async () => {
    let answer: unknown = { devices: [{ id: 7, name: "Odd" }, { ...DEVICES[0], last_sign_in: null }] };
    mockFetch((input) => String(input).includes("/api/settings/signed-in-devices")
      ? jsonResponse(answer) : new Response(null, { status: 404 }));
    const first = render(<SignedInDevices />);
    expect(await screen.findByText("Pixel")).toBeInTheDocument();
    expect(screen.queryByText("Odd")).not.toBeInTheDocument();
    expect(screen.getByText("Not used yet")).toBeInTheDocument();
    first.unmount();
    answer = { devices: "x" };
    render(<SignedInDevices />);
    expect(await screen.findByText("Could not read the signed-in devices.")).toBeInTheDocument();
  });

  it("says what removing means for a phone and for a cluster computer", async () => {
    mockFetch((input) => String(input).includes("/api/settings/signed-in-devices")
      ? jsonResponse({ devices: DEVICES }) : new Response(null, { status: 404 }));
    render(<SignedInDevices />);
    fireEvent.click(await screen.findByRole("button", { name: "Remove Pixel" }));
    expect(await screen.findByText(/approve it again\. It may have to be paired again first/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Deskbox" }));
    expect(await screen.findByText(/goes on working for your cluster/)).toBeInTheDocument();
  });

  it.each([[true, /pair it again/], [false, /approve it again/]])(
    "says after the removal what the device needs (key gone: %s)", async (unpaired, words) => {
      mockFetch((input, init) => {
        if (init?.method === "DELETE") return jsonResponse({ removed: true, unpaired, key_kept: !unpaired });
        return String(input).includes("/api/settings/signed-in-devices")
          ? jsonResponse({ devices: [DEVICES[0]] }) : new Response(null, { status: 404 });
      });
      render(<SignedInDevices />);
      fireEvent.click(await screen.findByRole("button", { name: "Remove Pixel" }));
      fireEvent.click(await screen.findByRole("button", { name: "Remove" }));
      expect(await screen.findByText(/^Pixel is signed out\./)).toHaveTextContent(words);
    });

  it("a removal that ends late leaves the question about another device open", async () => {
    const answers: Array<(r: Response) => void> = [];
    let tries = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      if (init?.method === "DELETE") {
        tries += 1;
        if (tries === 1) return Promise.resolve(new Response(null, { status: 500 }));
        return new Promise((resolve) => { answers.push(resolve); });
      }
      return Promise.resolve(String(input).includes("/api/settings/signed-in-devices")
        ? jsonResponse({ devices: DEVICES }) : new Response(null, { status: 404 }));
    });
    render(<SignedInDevices />);
    fireEvent.click(await screen.findByRole("button", { name: "Remove Pixel" }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove" }));
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(answers).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "Remove Deskbox" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("Remove Deskbox?");
    answers[0]!(jsonResponse({ removed: true, unpaired: true }));
    expect(await screen.findByText(/^Pixel is signed out\./)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toHaveTextContent("Remove Deskbox?");
  });
});
