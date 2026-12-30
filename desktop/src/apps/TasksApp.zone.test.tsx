import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { TasksApp } from "./TasksApp";
import { describeSchedule, otherZone } from "./TasksApp.schedule";

const TASK = {
  id: 1, name: "Morning brief", agent_name: null, schedule: "0 8 * * *", timezone: "", command: "create_backup",
  description: "", enabled: true, last_run: null, cannot_run: true, last_result: null,
};
const PRESET = { id: 7, name: "Nightly care", description: "", tasks: [{ name: "Backup", schedule: "0 3 * * *", command: "create_backup" }] };
const answer = (body: unknown, status = 200) => ({
  ok: status < 400, status, headers: { get: () => "application/json" }, json: async () => body,
});
const calls = vi.fn();
let routes: Record<string, () => unknown>;

beforeEach(() => {
  calls.mockReset();
  routes = {
    "GET /api/tasks": () => answer([TASK]),
    "GET /api/tasks/presets": () => answer([PRESET]),
    "GET /api/agents": () => answer([{ name: "mira" }]),
  };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url}`;
    calls(key, init?.body);
    return routes[key]?.() ?? answer({}, 500);
  });
  const real = Intl.DateTimeFormat.prototype.resolvedOptions;
  vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockImplementation(function (this: Intl.DateTimeFormat) {
    return { ...real.call(this), timeZone: "Europe/London" };
  });
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

async function openNew() {
  render(<TasksApp windowId="w1" />);
  await screen.findByRole("button", { name: "Morning brief" });
  fireEvent.click(screen.getByRole("button", { name: "Add routine" }));
  return screen.findByRole("dialog", { name: "New routine" });
}

describe("Routines: whose clock", () => {
  it("names the zone of a routine that counts in another one", async () => {
    render(<TasksApp windowId="w1" />);
    const row = await screen.findByRole("button", { name: "Morning brief" });
    expect(row).toHaveTextContent("Every day at 08:00 (UTC)");
    fireEvent.click(row);
    expect(within(screen.getByRole("main")).getByText("Times are in UTC.")).toBeInTheDocument();
    expect(otherZone("0 8 * * *", "Europe/London")).toBeNull();
    expect(otherZone("*/5 * * * *", "")).toBeNull();
    expect(otherZone("0 8 * * 1,3", "")).toBe("UTC");
  });

  it("saves a new routine on the clock of this person", async () => {
    routes["POST /api/tasks"] = () => answer({ status: "created", id: 2 });
    const dialog = await openNew();
    for (const [label, value] of [["Name", "Backup"], ["Schedule (cron)", "0 8 * * *"], ["Command", "create_backup"]] as const) {
      fireEvent.change(within(dialog).getByLabelText(label), { target: { value } });
    }
    expect(within(dialog).queryByText(/Times are in/)).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "Add Routine" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = calls.mock.calls.find(([key]) => key === "POST /api/tasks");
    expect(JSON.parse(String(sent?.[1])).timezone).toBe("Europe/London");
  });

  it("leaves the zone of an edited routine alone and names it", async () => {
    routes["PUT /api/tasks/1"] = () => answer({ status: "updated", id: 1 });
    render(<TasksApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Morning brief" }));
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit routine" });
    expect(within(dialog).getByText("Times are in UTC.")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Save Changes" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = calls.mock.calls.find(([key]) => key === "PUT /api/tasks/1");
    expect(JSON.parse(String(sent?.[1]))).not.toHaveProperty("timezone");
  });

  it("says that the command is the trouble, not the schedule", async () => {
    render(<TasksApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Morning brief" }));
    expect(screen.getByText("This routine cannot run: its command is not supported.")).toBeInTheDocument();
  });

  it("calls only even steps an interval", () => {
    for (const s of ["*/45 * * * *", "*/60 * * * *", "0 */5 * * *", "0 */24 * * *"]) expect(describeSchedule(s)).toBeNull();
    expect(describeSchedule("*/30 * * * *")).toBe("Every 30 minutes");
    expect(describeSchedule("0 */12 * * *")).toBe("Every 12 hours");
  });
});

describe("Routines: agents that come late", () => {
  it("asks for the agents again when the dialog opens", async () => {
    let up = false;
    routes["GET /api/agents"] = () => (up ? answer([{ name: "mira" }]) : answer({}, 500));
    render(<TasksApp windowId="w1" />);
    await screen.findByRole("button", { name: "Morning brief" });
    up = true;
    fireEvent.click(screen.getByRole("button", { name: "Add routine" }));
    fireEvent.click(await screen.findByRole("button", { name: "Nightly care" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Add preset" })).toBeEnabled());
  });

  it("takes the first agent when the list arrives after the preset was opened", async () => {
    let arrive: (v: unknown) => void = () => {};
    routes["GET /api/agents"] = () => new Promise((done) => { arrive = done; });
    await openNew();
    fireEvent.click(await screen.findByRole("button", { name: "Nightly care" }));
    expect(screen.getByRole("button", { name: "Add preset" })).toBeDisabled();
    await act(async () => arrive(answer([{ name: "mira" }])));
    expect(screen.getByRole("button", { name: "Add preset" })).toBeEnabled();
    expect(screen.getByLabelText("Agent")).toHaveValue("mira");
  });

  it("stays open while a preset is being added", async () => {
    let finish: (v: unknown) => void = () => {};
    routes["POST /api/tasks/presets/7/apply"] = () => new Promise((done) => { finish = done; });
    await openNew();
    fireEvent.click(await screen.findByRole("button", { name: "Nightly care" }));
    fireEvent.click(await screen.findByRole("button", { name: "Add preset" }));
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(screen.getByRole("dialog", { name: "Nightly care" })).toBeInTheDocument();
    await act(async () => finish(answer({ tasks_created: 1 })));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});
