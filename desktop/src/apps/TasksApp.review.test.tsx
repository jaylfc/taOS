import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { TasksApp } from "./TasksApp";

const task = (id: number, name: string, extra: Record<string, unknown> = {}) => ({
  id, name, agent_name: "Mira", schedule: "0 8 * * 1-5", command: "backup.sh",
  description: "desc", enabled: true, last_run: null, ...extra,
});

function serve(tasks: unknown[] = [task(1, "Morning brief")], toggleOk = true) {
  const mock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    if (url === "/api/tasks") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve(tasks) });
    if (url === "/api/tasks/presets") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
    if (url === "/api/agents") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([{ name: "Mira", display_name: "Mira" }]) });
    if (String(url).endsWith("/toggle")) {
      return Promise.resolve(toggleOk
        ? { ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve({ status: "toggled" }) }
        : { ok: false, status: 500, headers: { get: () => "application/json" }, json: () => Promise.reject(new Error("x")) });
    }
    return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

afterEach(() => vi.unstubAllGlobals());

describe("tasks review repairs", () => {
  it("keeps the agent select when editing a routine", async () => {
    serve();
    render(<TasksApp windowId="w1" />);
    fireEvent.contextMenu(await screen.findByRole("button", { name: "Morning brief" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Edit" }));
    expect(await screen.findByRole("dialog", { name: "Edit routine" })).toBeInTheDocument();
    expect(screen.getByLabelText("Agent (optional)")).toBeInTheDocument();
  });

  it("shows a toggle failure from the row menu and clears it when deleting", async () => {
    serve([task(1, "Morning brief")], false);
    render(<TasksApp windowId="w1" />);
    const row = await screen.findByRole("button", { name: "Morning brief" });
    fireEvent.contextMenu(row);
    fireEvent.click(screen.getByRole("menuitem", { name: "Switch off" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Toggle failed (500)");

    fireEvent.contextMenu(row);
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete" }));
    const dialog = await screen.findByRole("dialog", { name: /Delete "Morning brief"\?/ });
    expect(within(dialog).queryByRole("alert")).toBeNull();
    expect(screen.queryByText("Toggle failed (500)")).toBeNull();
  });

  it("works with the keyboard", async () => {
    serve();
    render(<TasksApp windowId="w1" />);
    const row = await screen.findByRole("button", { name: "Morning brief" });
    fireEvent.contextMenu(row);
    const menu = screen.getByRole("menu");
    fireEvent.keyDown(menu, { key: "Tab" });
    fireEvent.keyDown(menu, { key: "ArrowDown" });
    fireEvent.keyDown(menu, { key: "ArrowUp" });
    fireEvent.keyDown(menu, { key: "Enter" });
    fireEvent.keyDown(menu, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();

    fireEvent.contextMenu(row);
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete" }));
    const dialog = await screen.findByRole("dialog", { name: /Delete "Morning brief"\?/ });
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: /Delete "Morning brief"\?/ })).toBeNull();
  });
});
