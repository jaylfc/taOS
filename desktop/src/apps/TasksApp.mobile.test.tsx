import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => true }));

import { TasksApp } from "./TasksApp";

const task = (id: number, name: string, extra: Record<string, unknown> = {}) => ({
  id, name, agent_name: "Mira", schedule: "0 8 * * 1-5", command: "backup.sh",
  description: "desc", enabled: true, last_run: null, ...extra,
});

function serve(tasks: unknown[] = [task(1, "Morning brief")]) {
  const mock = vi.fn().mockImplementation((url: string) => {
    if (url === "/api/tasks") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve(tasks) });
    if (url === "/api/tasks/presets") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
    if (url === "/api/agents") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([{ name: "Mira" }]) });
    return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("tasks mobile", () => {
  it("list then page back", async () => {
    Object.defineProperty(window, "innerWidth", { writable: true, configurable: true, value: 390 });
    window.matchMedia = vi.fn().mockImplementation((q: string) => ({
      matches: true, media: q, onchange: null, addListener: vi.fn(), removeListener: vi.fn(),
      addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn(),
    }));
    serve();
    render(<TasksApp windowId="w1" />);
    expect(await screen.findByRole("heading", { name: "Routines" })).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Morning brief" }));
    expect(screen.getByRole("button", { name: /back to routines/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /back to routines/i }));
    expect(screen.getByRole("heading", { name: "Routines" })).toBeInTheDocument();
  });
});
