import { it, expect, afterEach, vi } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { ModelsApp } from "./ModelsApp";
import { calls, fakeServer, provider } from "./models/__tests__/testServer";

const realFetch = global.fetch;
afterEach(() => {
  cleanup();
  global.fetch = realFetch;
  vi.restoreAllMocks();
});

it("reads its lists on open and then waits, it does not fetch in a loop", async () => {
  const server = fakeServer({ providers: [provider({ name: "Alpha" })] });
  global.fetch = server as unknown as typeof fetch;
  render(<ModelsApp windowId="w" initialPage="cloud" />);
  await screen.findByRole("heading", { name: "Alpha" });
  await new Promise((r) => setTimeout(r, 500));
  expect(calls(server, "GET", "/api/providers/types")).toHaveLength(1);
  // Once on open, and once more when the provider types or computer name arrive.
  expect(calls(server, "GET", "/api/providers").length).toBeLessThanOrEqual(3);
});
