import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { render, screen, fireEvent, cleanup, act } from "@testing-library/react";
import { ModelsApp } from "./ModelsApp";
import { calls, fakeServer, provider, type ServerState } from "./models/__tests__/testServer";

const realFetch = global.fetch;
const realWidth = window.innerWidth;
const realMatchMedia = window.matchMedia;

beforeEach(() => {
  window.innerWidth = 390;
  window.matchMedia = ((query: string) => ({
    matches: true,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  })) as unknown as typeof window.matchMedia;
});
afterEach(() => {
  cleanup();
  window.innerWidth = realWidth;
  window.matchMedia = realMatchMedia;
  global.fetch = realFetch;
  vi.restoreAllMocks();
});

async function open(state: ServerState) {
  const server = fakeServer(state);
  global.fetch = server as unknown as typeof fetch;
  render(<ModelsApp windowId="w" initialPage="cloud" />);
  await screen.findByRole("button", { name: /^alpha/i });
  return server;
}

/** Come back to the window and wait for the list to have been read again. */
async function refocus(server: ReturnType<typeof fakeServer>) {
  const before = calls(server, "GET", "/api/providers").length;
  fireEvent.focus(window);
  // The focus refresh is held back for a second to join bursts.
  await act(async () => {
    await new Promise((r) => setTimeout(r, 1300));
  });
  expect(calls(server, "GET", "/api/providers").length).toBeGreaterThan(before);
}

describe("cloud services on a phone", { timeout: 20_000 }, () => {
  it("opens on the list, not on a service", async () => {
    await open({ providers: [provider({ name: "Alpha" })] });
    expect(screen.queryByRole("button", { name: /check now/i })).toBeNull();
  });

  it("stays on the list after a refresh", async () => {
    const server = await open({ providers: [provider({ name: "Alpha" })] });
    fireEvent.click(screen.getByRole("button", { name: /^alpha/i }));
    fireEvent.click(screen.getByRole("button", { name: /back to cloud services/i }));
    await refocus(server);
    expect(screen.queryByRole("button", { name: /check now/i })).toBeNull();
  });

  it("goes back to the list when the chosen service is gone", async () => {
    const state = { providers: [provider({ name: "Alpha" }), provider({ name: "Beta" })] };
    const server = await open(state);
    fireEvent.click(screen.getByRole("button", { name: /^beta/i }));
    await screen.findByRole("button", { name: /check now/i });
    state.providers = [provider({ name: "Alpha" })];
    await refocus(server);
    expect(screen.queryByRole("button", { name: /check now/i })).toBeNull();
  });
});
