import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { ModelsApp } from "./ModelsApp";
import { calls, fakeServer, provider } from "./models/__tests__/testServer";

const realFetch = global.fetch;
afterEach(() => {
  cleanup();
  global.fetch = realFetch;
  vi.restoreAllMocks();
});

const answer = (status: number, body: unknown = {}) => ({
  ok: status < 400,
  status,
  headers: new Headers({ "content-type": "application/json" }),
  json: async () => body,
});

/** Removes Alpha with "also delete the key" ticked; the key delete answers as `keyDelete` says. */
async function removeWithKey(keyDelete: () => unknown) {
  const state = { providers: [provider({ name: "Alpha", api_key_secret: "provider-Alpha-key" })] };
  const server = fakeServer(state);
  const usual = server.getMockImplementation()!;
  server.mockImplementation(async (url, init) => {
    if (init?.method === "DELETE" && url === "/api/providers/Alpha") state.providers = [];
    if (init?.method === "DELETE" && url.startsWith("/api/secrets/")) {
      return (await keyDelete()) as Awaited<ReturnType<typeof usual>>;
    }
    return usual(url, init);
  });
  global.fetch = server as unknown as typeof fetch;
  render(<ModelsApp windowId="w" initialPage="cloud" />);
  fireEvent.click(await screen.findByRole("button", { name: /^remove alpha$/i }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("checkbox"));
  fireEvent.click(within(dialog).getByRole("button", { name: /^remove$/i }));
  // The list is read again and Alpha is no longer on it.
  await screen.findByText(/no cloud services configured yet/i);
  return server;
}

describe("removing a service when its key cannot be deleted", () => {
  it.each([
    ["a refusal", () => answer(409, { error: "Secret is write_once" })],
    ["no answer", () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("says so after %s, with the service gone, and can try again", async (_what, first) => {
    let attempts = 0;
    const server = await removeWithKey(() => (++attempts === 1 ? first() : answer(200)));
    const notice = await screen.findByRole("alert");
    expect(notice.textContent).toMatch(/alpha was removed.*provider-Alpha-key/i);
    fireEvent.click(within(notice).getByRole("button", { name: /delete key again/i }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(calls(server, "DELETE", "/api/secrets/provider-Alpha-key")).toHaveLength(2);
  });

  it("keeps the first notice when a second key is left behind", async () => {
    const state = {
      providers: ["Alpha", "Beta"].map((name) => provider({ name, api_key_secret: `provider-${name}-key` })),
    };
    const server = fakeServer(state);
    const usual = server.getMockImplementation()!;
    server.mockImplementation(async (url, init) => {
      if (init?.method === "DELETE" && url.startsWith("/api/providers/")) {
        state.providers = state.providers.filter((p) => !url.endsWith(`/${p.name}`));
      }
      if (init?.method === "DELETE" && url.startsWith("/api/secrets/")) {
        return answer(500) as Awaited<ReturnType<typeof usual>>;
      }
      return usual(url, init);
    });
    global.fetch = server as unknown as typeof fetch;
    render(<ModelsApp windowId="w" initialPage="cloud" />);
    for (const name of ["Alpha", "Beta"]) {
      fireEvent.click(await screen.findByRole("button", { name: `Remove ${name}` }));
      const dialog = await screen.findByRole("dialog");
      fireEvent.click(within(dialog).getByRole("checkbox"));
      fireEvent.click(within(dialog).getByRole("button", { name: /^remove$/i }));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    }
    await waitFor(() => expect(screen.getAllByRole("alert")).toHaveLength(2));
  });

  it("says nothing when the key is deleted", async () => {
    await removeWithKey(() => answer(200));
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
