import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { TasksApp } from "./TasksApp";

const task = (id: number, name: string, extra: Record<string, unknown> = {}) => ({
  id, name, agent_name: "Mira", schedule: "0 8 * * 1-5", command: "backup.sh",
  description: "desc", enabled: true, last_run: null, ...extra,
});

function serve(tasks: unknown[] = [task(1, "Morning brief")]) {
  const mock = vi.fn().mockImplementation((url: string) => {
    if (url === "/api/tasks") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve(tasks) });
    if (url === "/api/tasks/presets") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
    if (url === "/api/agents") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([{ name: "Mira", display_name: "Mira" }]) });
    return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

afterEach(() => vi.unstubAllGlobals());

describe("tasks look", () => {
  it("row menu", async () => {
    serve();
    render(<TasksApp windowId="w1" />);
    fireEvent.contextMenu(await screen.findByRole("button", { name: "Morning brief" }));
    for (const name of ["Open", "Switch off", "Edit", "Delete"]) {
      expect(screen.getByRole("menuitem", { name })).toBeInTheDocument();
    }
  });

  it("idle no loop", async () => {
    const mock = serve();
    render(<TasksApp windowId="w1" />);
    await screen.findByRole("button", { name: "Morning brief" });
    const settled = mock.mock.calls.length;
    await new Promise((r) => setTimeout(r, 300));
    expect(mock.mock.calls.length).toBe(settled);
  });

  it("empty and error states", async () => {
    // empty
    let mock = vi.fn().mockImplementation((url: string) => {
      if (url === "/api/tasks") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
      if (url === "/api/tasks/presets") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
      if (url === "/api/agents") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
      return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
    });
    vi.stubGlobal("fetch", mock);
    const { unmount } = render(<TasksApp windowId="w1" />);
    expect(await screen.findByText("No routine yet")).toBeInTheDocument();
    unmount();
    vi.unstubAllGlobals();

    // error
    mock = vi.fn().mockImplementation((url: string) => {
      if (url === "/api/tasks") return Promise.resolve({ ok: false, status: 500, headers: { get: () => "text/plain" }, json: () => Promise.reject(new Error("x")) });
      if (url === "/api/tasks/presets") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
      if (url === "/api/agents") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
      return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
    });
    vi.stubGlobal("fetch", mock);
    render(<TasksApp windowId="w1" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The routine list could not be read.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

});
