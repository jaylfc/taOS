import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { ModelsApp } from "./ModelsApp";
import { calls, fakeServer, provider, type ServerState } from "./models/__tests__/testServer";

const realFetch = global.fetch;
afterEach(() => {
  cleanup();
  global.fetch = realFetch;
  document.cookie = "csrf_token=; Max-Age=0";
  vi.restoreAllMocks();
});

async function open(state: ServerState) {
  const server = fakeServer(state);
  global.fetch = server as unknown as typeof fetch;
  render(<ModelsApp windowId="w" initialPage="cloud" />);
  await screen.findByRole("heading", { name: "Alpha" });
  return server;
}

const shared = () => [
  provider({ name: "Alpha", api_key_secret: "provider-Alpha-key" }),
  provider({ name: "Beta", api_key_secret: "provider-Alpha-key" }),
];

async function replaceKey() {
  fireEvent.click(screen.getByRole("button", { name: /replace key/i }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText(/new api key/i), { target: { value: "test-value" } });
  return dialog;
}

describe("replacing a shared key", () => {
  it("names who else uses it and saves a new key for this one by default", async () => {
    const server = await open({ providers: shared() });
    const dialog = await replaceKey();
    expect(dialog.textContent).toContain("Also used by Beta");
    const own = within(dialog).getByRole("radio", { name: /new key for alpha only/i });
    expect((own as HTMLInputElement).checked).toBe(true);
    fireEvent.click(within(dialog).getByRole("button", { name: /^save$/i }));
    await waitFor(() => expect(calls(server, "PATCH", "/api/providers/Alpha")).toHaveLength(1));
    expect(calls(server, "PUT")).toHaveLength(0);
    expect(calls(server, "DELETE")).toHaveLength(0);
    expect(calls(server, "POST", "/api/secrets")).toHaveLength(1);
  });

  it("changes the shared key only when that is chosen", async () => {
    const server = await open({ providers: shared() });
    const dialog = await replaceKey();
    fireEvent.click(within(dialog).getByRole("radio", { name: /change the shared key/i }));
    fireEvent.click(within(dialog).getByRole("button", { name: /^save$/i }));
    await waitFor(() => expect(calls(server, "PUT", "/api/secrets/provider-Alpha-key")).toHaveLength(1));
    expect(calls(server, "POST", "/api/secrets")).toHaveLength(0);
  });
});

const DIALOGS = [
  ["add", /add cloud service/i],
  ["edit", /change address/i],
  ["remove", /^remove alpha$/i],
] as const;

describe("dialogs from the keyboard", () => {
  it.each(DIALOGS)("%s: focus goes in, stays in, Escape closes, focus comes back", async (_kind, name) => {
    await open({ providers: [provider({ name: "Alpha" })] });
    const opener = screen.getByRole("button", { name });
    opener.focus();
    fireEvent.click(opener);
    const dialog = await screen.findByRole("dialog");
    expect(dialog.contains(document.activeElement)).toBe(true);
    const items = Array.from(
      dialog.querySelectorAll<HTMLElement>("button:not([disabled]), input, select"),
    );
    items[items.length - 1]!.focus();
    fireEvent.keyDown(items[items.length - 1]!, { key: "Tab" });
    expect(document.activeElement).toBe(items[0]);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it.each([
    ["removal", /^remove alpha$/i, /^remove$/i],
    ["add", /add cloud service/i, /^save$/i],
  ])("stays open on Escape while the %s is under way", async (_what, opener, confirm) => {
    const server = await open({ providers: [provider({ name: "Alpha" })] });
    const answer = server.getMockImplementation()!;
    server.mockImplementation((url, init) => {
      const writes = (init?.method ?? "GET") !== "GET";
      return writes ? new Promise(() => {}) : answer(url, init);
    });
    fireEvent.click(screen.getByRole("button", { name: opener }));
    const dialog = await screen.findByRole("dialog");
    const name = within(dialog).queryByLabelText(/^name$/i);
    if (name) fireEvent.change(name, { target: { value: "Gamma" } });
    fireEvent.click(within(dialog).getByRole("button", { name: confirm }));
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.getByRole("dialog")).toBeDefined();
  });

  it("removes with the CSRF token", async () => {
    document.cookie = "csrf_token=abc123";
    const server = await open({ providers: [provider({ name: "Alpha" })] });
    fireEvent.click(screen.getByRole("button", { name: /^remove alpha$/i }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /^remove$/i }));
    await waitFor(() => expect(calls(server, "DELETE", "/api/providers/Alpha")).toHaveLength(1));
    const headers = new Headers(calls(server, "DELETE")[0]![1]!.headers);
    expect(headers.get("X-CSRF-Token")).toBe("abc123");
  });
});
