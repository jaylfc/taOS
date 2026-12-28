import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DEVICES_CHANGED } from "@/lib/devices-changed";
import { ClusterApp } from "./ClusterApp";

const device = {
  device_id: "d1", user_id: "u", platform: "embedded", display_name: "Slate",
  scopes: "agents:read", blocked: false, created_at: 1, last_seen: 1,
};

const width = window.innerWidth;
afterEach(() => {
  vi.unstubAllGlobals();
  window.innerWidth = width;
});

describe("ClusterApp devices on a phone", () => {
  it("stays on the list after Back when a device changes", async () => {
    window.innerWidth = 390;
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: true, media: query, addEventListener: () => {}, removeEventListener: () => {},
      addListener: () => {}, removeListener: () => {},
    }));
    const fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const body = url === "/api/devices" ? { items: [device] }
        : url.endsWith("/rights") ? { rights: [] } : [];
      return { ok: true, status: 200, json: async () => body } as Response;
    });
    vi.stubGlobal("fetch", fetch);
    render(<ClusterApp windowId="w" />);
    fireEvent.click(screen.getByRole("button", { name: "Show devices" }));
    const back = await screen.findByRole("button", { name: /Cluster devices/ });
    const track = () => screen.getByTestId("mobile-split-view").firstElementChild as HTMLElement;
    expect(track().style.transform).toBe("translateX(-50%)");
    fireEvent.click(back);
    const calls = () => fetch.mock.calls.filter(([u]) => u === "/api/devices").length;
    const before = calls();
    act(() => void window.dispatchEvent(new Event(DEVICES_CHANGED)));
    await waitFor(() => expect(calls()).toBeGreaterThan(before));
    await act(async () => {});
    // both panes stay in the page: the slider says which one is on screen
    expect(track().style.transform).toBe("translateX(0)");
  });
});
