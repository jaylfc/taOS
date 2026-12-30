import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { TasksApp } from "./TasksApp";

const task = (id: number, name: string, extra: Record<string, unknown> = {}) => ({
  id, name, agent_name: "Mira", schedule: "0 8 * * 1-5", command: "backup.sh",
  description: "desc", enabled: true, last_run: null, ...extra,
});

function serve(tasks: unknown[] = [task(1, "Morning brief")], presets: unknown[] = []) {
  const mock = vi.fn().mockImplementation((url: string) => {
    if (url === "/api/tasks") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve(tasks) });
    if (url === "/api/tasks/presets") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve(presets) });
    if (url === "/api/agents") return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([{ name: "Mira" }]) });
    return Promise.resolve({ ok: true, status: 200, headers: { get: () => "application/json" }, json: () => Promise.resolve([]) });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

afterEach(() => vi.unstubAllGlobals());

describe("tasks repairs", () => {
  it("shows calendar icon and state words in the list row, dims switched off", async () => {
    serve([task(1, "Morning brief", { enabled: true }), task(2, "Paused job", { enabled: false })]);
    render(<TasksApp windowId="w1" />);
    const onRow = await screen.findByRole("button", { name: "Morning brief" });
    const offRow = screen.getByRole("button", { name: "Paused job" });
    // icon present (calendar-clock uses an svg), no "On"/"Off" badge text node as the only content
    expect(onRow.querySelector("svg")).toBeTruthy();
    expect(offRow.querySelector("svg")).toBeTruthy();
    // state is said in words in the second line
    expect(onRow.textContent).toContain("On");
    expect(offRow.textContent).toContain("Switched off");
    // switched off is dimmed but still readable
    expect(offRow.textContent).toContain("Switched off");
    const name = offRow.querySelector("span.truncate.text-sm");
    expect(name?.className ?? "").toMatch(/text-shell-text\/80/);
  });

  it("shows schedule in plain words in list and detail, keeps raw in detail", async () => {
    serve([task(1, "Morning brief", { schedule: "0 8 * * 1-5" })]);
    render(<TasksApp windowId="w1" />);
    const row = await screen.findByRole("button", { name: "Morning brief" });
    expect(row.textContent).toContain("On weekdays at 08:00");
    fireEvent.click(row);
    const main = screen.getByRole("main");
    expect(within(main).getByText("On weekdays at 08:00")).toBeInTheDocument();
    expect(within(main).getByText("0 8 * * 1-5")).toBeInTheDocument();
  });

  it("shows a live schedule hint in the dialog and keeps unknown schedules as-is", async () => {
    serve([task(1, "Morning brief", { schedule: "0 8 * * 1,3,5" })]);
    render(<TasksApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Add routine" }));
    const dialog = await screen.findByRole("dialog", { name: "New routine" });
    const sched = within(dialog).getByLabelText("Schedule (cron)");
    fireEvent.change(sched, { target: { value: "0 8 * * 1-5" } });
    expect(within(dialog).getByText("On weekdays at 08:00")).toBeInTheDocument();
    fireEvent.change(sched, { target: { value: "0 8 * * 1,3,5" } });
    expect(within(dialog).queryByText("On weekdays at 08:00")).toBeNull();
    // unknown form: no crash, no wrong hint
    expect(within(dialog).getByLabelText("Schedule (cron)")).toHaveValue("0 8 * * 1,3,5");
  });

  it("keeps the switch at the right edge of its detail row", async () => {
    serve([task(1, "Morning brief")]);
    render(<TasksApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Morning brief" }));
    const sw = screen.getByRole("switch", { name: "Switched on" });
    const row = sw.parentElement as HTMLElement;
    // the switch's own row must place label and switch on one line with space between
    expect(row.className).toMatch(/flex/);
    expect(row.className).toMatch(/justify-between/);
    expect(row.className).not.toMatch(/flex-col/);
    expect(row.className).not.toMatch(/\bblock\b/);
  });

  it("shows all presets in the dialog", async () => {
    const presets = [
      { id: 1, name: "Morning brief", description: "d", schedule: "0 8 * * *", command: "x" },
      { id: 2, name: "Inbox check", description: "d", schedule: "0 9 * * *", command: "x" },
      { id: 3, name: "Weekly summary", description: "d", schedule: "0 10 * * 1", command: "x" },
    ];
    serve([task(1, "Morning brief")], presets);
    render(<TasksApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Add routine" }));
    const dialog = await screen.findByRole("dialog", { name: "New routine" });
    expect(within(dialog).getByRole("button", { name: "Morning brief" })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Inbox check" })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Weekly summary" })).toBeInTheDocument();
  });
});
