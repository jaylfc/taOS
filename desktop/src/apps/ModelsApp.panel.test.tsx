import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { ModelsApp } from "./ModelsApp";
import { calls, engine, fakeServer, provider, type ServerState } from "./models/__tests__/testServer";

const realFetch = global.fetch;
afterEach(() => {
  cleanup();
  global.fetch = realFetch;
  vi.restoreAllMocks();
});

function open(state: ServerState, page: "computers" | "cloud" = "cloud") {
  const server = fakeServer(state);
  global.fetch = server as unknown as typeof fetch;
  render(<ModelsApp windowId="w" initialPage={page} />);
  return server;
}

async function openEngine(state: ServerState) {
  const server = open(state, "computers");
  fireEvent.click(await screen.findByRole("button", { name: /^box/i }));
  await screen.findByRole("heading", { name: "box" });
  return server;
}

describe("provider detail", () => {
  it("does not keep the first provider's check result under the second", async () => {
    open({ providers: [provider({ name: "Alpha" }), provider({ name: "Beta" })] });
    fireEvent.click(await screen.findByRole("button", { name: /check now/i }));
    await screen.findByText(/answered in 7 ms/i);
    fireEvent.click(screen.getByRole("button", { name: /^beta/i }));
    await screen.findByRole("heading", { name: "Beta" });
    expect(screen.queryByText(/answered in 7 ms/i)).toBeNull();
  });

  it("does not save keep alive when the field is left unchanged", async () => {
    const server = await openEngine({ providers: [engine({ name: "box" })] });
    const field = screen.getByRole("spinbutton");
    fireEvent.focus(field);
    fireEvent.blur(field);
    expect(calls(server, "PATCH")).toHaveLength(0);
  });

  it.each(["", "61", "-1", "2.5"])("refuses keep alive %j with a sentence", async (value) => {
    const server = await openEngine({ providers: [engine({ name: "box" })] });
    const field = screen.getByRole("spinbutton");
    fireEvent.change(field, { target: { value } });
    fireEvent.blur(field);
    expect(screen.getByRole("alert").textContent).toBe("Enter a number from 0 to 60.");
    expect(calls(server, "PATCH")).toHaveLength(0);
  });

  it("saves a changed, valid keep alive", async () => {
    const server = await openEngine({ providers: [engine({ name: "box" })] });
    const field = screen.getByRole("spinbutton");
    fireEvent.change(field, { target: { value: "5" } });
    fireEvent.blur(field);
    await waitFor(() => expect(calls(server, "PATCH", "/api/providers/box")).toHaveLength(1));
    expect(calls(server, "PATCH")[0]![1]!.body).toBe('{"keep_alive_minutes":5}');
  });

  it.each([
    ["Start", "stopped"],
    ["Stop", "running"],
    ["Force stop", "draining"],
  ] as const)("shows why %s was refused", async (button, lifecycle) => {
    await openEngine({
      providers: [engine({ name: "box", lifecycle_state: lifecycle })],
      refuse: { path: /\/(start|stop)$/, error: "No memory left for this engine" },
    });
    fireEvent.click(screen.getByRole("button", { name: button }));
    expect((await screen.findByRole("alert")).textContent).toBe("No memory left for this engine");
  });

  it("says Slow and Not checked for engines, not Not answering", async () => {
    open(
      { providers: [engine({ name: "box", status: "slow" }), engine({ name: "new", status: "unknown" })] },
      "computers",
    );
    expect((await screen.findByRole("button", { name: /^box/i })).textContent).toContain("Slow");
    expect(screen.getByRole("button", { name: /^new/i }).textContent).toContain("Not checked");
  });

  it("shows all models of a service when asked", async () => {
    const models = Array.from({ length: 75 }, (_, i) => ({ id: `model-${i + 1}` }));
    open({ providers: [provider({ name: "Alpha", models })] });
    fireEvent.click(await screen.findByRole("button", { name: "Show all 75" }));
    expect(screen.getByText("model-75")).toBeDefined();
  });
});

describe("running downloads", () => {
  it("shows a download the controller has not started yet once, on its model", async () => {
    open(
      { providers: [], downloads: [{ id: "gemma-q4", download_id: "gemma-q4", app_id: "gemma", percent: 0, status: "pending" }] },
      "computers",
    );
    const button = await screen.findByRole("button", { name: "Download Gemma" });
    await waitFor(() => expect(button.hasAttribute("disabled")).toBe(true));
    expect(screen.getAllByRole("progressbar")).toHaveLength(1);
  });
});
