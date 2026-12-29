import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, act, within } from "@testing-library/react";
import { ModelsApp } from "./ModelsApp";
import { calls, fakeServer } from "./models/__tests__/testServer";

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

const row = (variant: string) => ({
  id: `gemma-${variant}`,
  download_id: `gemma-${variant}`,
  app_id: "gemma",
  status: "downloading",
  percent: 10,
});

type Rule = (url: string, init?: RequestInit) => unknown;

function open(downloads: unknown[], rule: Rule = () => undefined) {
  const server = fakeServer({ providers: [], downloads });
  const usual = server.getMockImplementation()!;
  server.mockImplementation(async (url, init) => {
    const own = await rule(url, init);
    return (own === undefined ? usual(url, init) : own) as Awaited<ReturnType<typeof usual>>;
  });
  global.fetch = server as unknown as typeof fetch;
  render(<ModelsApp windowId="w" />);
  return server;
}

const rows = () => screen.queryAllByRole("progressbar");

/** Come back to the window; the focus refresh is held back for a second. */
async function refocus() {
  fireEvent.focus(window);
  await act(async () => {
    await new Promise((r) => setTimeout(r, 1300));
  });
}

describe("running downloads", { timeout: 20_000 }, () => {
  it("shows every download of one model and keeps its button busy", async () => {
    const server = open([row("q4"), row("q8")]);
    const button = await screen.findByRole("button", { name: "Download Gemma" });
    await waitFor(() => expect(rows()).toHaveLength(2));
    expect(button.hasAttribute("disabled")).toBe(true);
    await waitFor(() => {
      expect(calls(server, "GET", "/api/models/downloads/gemma-q4").length).toBeGreaterThan(0);
      expect(calls(server, "GET", "/api/models/downloads/gemma-q8").length).toBeGreaterThan(0);
    });
  });

  it("removes only the download that finished", async () => {
    let done = false;
    open([row("q4"), row("q8")], (url) =>
      url === "/api/models/downloads/gemma-q4" && done ? answer(200, { status: "complete" }) : undefined,
    );
    await screen.findByRole("button", { name: "Download Gemma" });
    await waitFor(() => expect(rows()).toHaveLength(2));
    done = true;
    await waitFor(() => expect(rows()).toHaveLength(1), { timeout: 5000 });
    expect(screen.getByRole("button", { name: "Download Gemma" }).hasAttribute("disabled")).toBe(true);
  });

  it("asks again after the first question failed, and stops once answered", async () => {
    let down = true;
    const server = open([row("q4")], (url) => (url === "/api/models/downloads" && down ? answer(503) : undefined));
    await screen.findByRole("button", { name: "Download Gemma" });
    await act(() => new Promise((r) => setTimeout(r, 300)));
    expect(rows()).toHaveLength(0);
    down = false;
    await refocus();
    await waitFor(() => expect(rows()).toHaveLength(1));
    const asked = calls(server, "GET", "/api/models/downloads").length;
    await refocus();
    expect(calls(server, "GET", "/api/models/downloads")).toHaveLength(asked);
  });

  it("shows one row when a download being started is also found running", async () => {
    let down = true;
    let started: (v: unknown) => void = () => {};
    open([row("q4")], (url, init) => {
      if (url === "/api/models/downloads" && down) return answer(503);
      if (init?.method === "POST" && url === "/api/models/download") {
        return new Promise((resolve) => (started = resolve));
      }
      return undefined;
    });
    const button = await screen.findByRole("button", { name: "Download Gemma" });
    await act(() => new Promise((r) => setTimeout(r, 300)));
    fireEvent.click(button);
    down = false;
    await refocus();
    // The one being started and the one found running are not yet known to be the same.
    expect(rows()).toHaveLength(2);
    await act(async () => started(answer(200, { download_id: "gemma-q4" })));
    await waitFor(() => expect(rows()).toHaveLength(1));
  });

  it("shows and follows downloads while the catalogue cannot be read", async () => {
    const server = open([row("q4")], (url) => (url === "/api/models" ? answer(500) : undefined));
    await screen.findByText("Could not load models");
    const section = await screen.findByRole("region", { name: "Downloads in progress" });
    expect(within(section).getByRole("progressbar")).toBeDefined();
    expect(screen.getByRole("button", { name: "Retry" })).toBeDefined();
    await waitFor(() => expect(calls(server, "GET", "/api/models/downloads/gemma-q4").length).toBeGreaterThan(0));
  });

  it("replaces the failed row when the card's Retry is refused again", async () => {
    open([row("q4")], (url, init) => {
      if (url === "/api/models/downloads/gemma-q4") return answer(200, { status: "error", error: "disk full" });
      if (init?.method === "POST" && url === "/api/models/download") return answer(500, { error: "still full" });
      return undefined;
    });
    await screen.findByText(/disk full/i);
    fireEvent.click(await screen.findByRole("button", { name: "Retry download of Gemma" }));
    await screen.findByText(/still full/i);
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });
});
