import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { DevicePin } from "../DevicePin";

const answer = (body: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(body), { status }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("DevicePin", () => {
  it("shows nothing on a taOS without it", async () => {
    const fetch = vi.fn(() => answer({}, 404));
    vi.stubGlobal("fetch", fetch);
    const { container } = render(<DevicePin />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it("sets a PIN with digits only and forgets what was typed", async () => {
    const fetch = vi.fn((_: string, init?: RequestInit) => answer({ set: init?.method === "PUT", off: false }));
    vi.stubGlobal("fetch", fetch);
    render(<DevicePin />);
    fireEvent.click(await screen.findByRole("button", { name: "Set a PIN" }));
    const field = screen.getByLabelText("New PIN, four digits") as HTMLInputElement;
    expect(field.type).toBe("password");
    expect(field.autocomplete).toBe("one-time-code"); // no browser may offer to keep it
    fireEvent.change(field, { target: { value: "4a07" } });
    expect(screen.getByRole("button", { name: "Save" })).toHaveProperty("disabled", true);
    fireEvent.change(field, { target: { value: "4071" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByRole("button", { name: "Change PIN" });
    expect(fetch).toHaveBeenLastCalledWith("/api/order-pin", expect.objectContaining({ method: "PUT", body: '{"pin":"4071"}' }));
    fireEvent.click(screen.getByRole("button", { name: "Change PIN" }));
    expect((screen.getByLabelText("New PIN, four digits") as HTMLInputElement).value).toBe("");
  });

  it("says why a PIN was refused", async () => {
    vi.stubGlobal("fetch", vi.fn((_: string, init?: RequestInit) =>
      init ? answer({ error: "This PIN is too easy to guess" }, 422) : answer({ set: false, off: false })));
    render(<DevicePin />);
    fireEvent.click(await screen.findByRole("button", { name: "Set a PIN" }));
    fireEvent.change(screen.getByLabelText("New PIN, four digits"), { target: { value: "1234" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect((await screen.findByRole("alert")).textContent).toBe("This PIN is too easy to guess");
  });

  it("says how long a pause lasts", async () => {
    vi.stubGlobal("fetch", vi.fn(() => answer({ set: true, off: false, wait_s: 290 })));
    render(<DevicePin />);
    expect(await screen.findByText(/wrong too often.*5 minutes/)).toBeTruthy();
  });

  it("opens a PIN that was switched off", async () => {
    const fetch = vi.fn((url: string) => answer({ set: true, off: !url.endsWith("/unlock") }));
    vi.stubGlobal("fetch", fetch);
    render(<DevicePin />);
    fireEvent.click(await screen.findByRole("button", { name: "Switch on again" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Switch on again" })).toBeNull());
    expect(fetch).toHaveBeenLastCalledWith("/api/order-pin/unlock", { method: "POST" });
  });
});
