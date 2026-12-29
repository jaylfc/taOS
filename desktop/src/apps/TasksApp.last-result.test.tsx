import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { TasksApp } from "./TasksApp";

const task = (id: number, name: string, extra: Record<string, unknown>) => ({
  id, name, agent_name: null, schedule: "0 3 * * *", command: "create_backup",
  description: "", enabled: true, ...extra,
});
const result = (started_at: number) => ({ started_at, duration_ms: 1, ok: true, reason: "" });
const shown = (at: number) => `Last: ${new Date(at * 1000).toLocaleString()}`;

describe("TasksApp last run time", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows the time of the result it names, last_run only without one", async () => {
    const tasks = [
      task(1, "Manual only", { last_run: null, last_result: result(1_800_000_000) }),
      task(2, "Run now later", { last_run: 1_700_000_000, last_result: result(1_800_000_500) }),
      task(3, "Old record", { last_run: 1_600_000_000 }),
    ];
    vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) =>
      Promise.resolve({
        ok: true,
        status: 200,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve(url === "/api/tasks" ? tasks : []),
      })));

    render(<TasksApp windowId="w1" />);
    await screen.findByText("Manual only");
    const text = document.body.textContent ?? "";
    expect(text).toContain(`${shown(1_800_000_000)} ok`);
    expect(text).toContain(`${shown(1_800_000_500)} ok`);
    expect(text).toContain(shown(1_600_000_000));
  });
});
