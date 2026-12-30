import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { TasksApp } from "./TasksApp";
import { presetResult } from "./TasksApp.preset";
import { localZone } from "./TasksApp.schedule";

const phone = vi.hoisted(() => ({ on: false }));
vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => phone.on }));

const PRESET = {
  id: 7, name: "Nightly care", description: "Backs up at night",
  tasks: [{ name: "Backup", schedule: "0 3 * * *", command: "create_backup" }],
};
const TASK = {
  id: 1, name: "Morning brief", agent_name: "gone", schedule: "0 8 * * 1-5", command: "create_backup",
  description: "desc", enabled: true, last_run: null, cannot_run: false, last_result: null,
};
const answer = (body: unknown, status = 200) => ({
  ok: status < 400, status, headers: { get: () => "application/json" }, json: async () => body,
});
const calls = vi.fn();
let routes: Record<string, () => unknown>;

beforeEach(() => {
  phone.on = false;
  calls.mockReset();
  routes = {
    "GET /api/tasks": () => answer([TASK]),
    "GET /api/tasks/presets": () => answer([PRESET]),
    "GET /api/agents": () => answer([{ name: "mira" }, { name: "tom" }]),
  };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url}`;
    calls(key, init?.body);
    return routes[key]?.() ?? answer({}, 500);
  });
});
afterEach(() => vi.unstubAllGlobals());

async function openPreset() {
  render(<TasksApp windowId="w1" />);
  await screen.findByRole("button", { name: "Morning brief" });
  fireEvent.click(screen.getByRole("button", { name: "Add routine" }));
  fireEvent.click(await screen.findByRole("button", { name: "Nightly care" }));
  return screen.findByRole("dialog", { name: "Nightly care" });
}

describe("Routines: presets", () => {
  it("shows what a preset adds and adds it for the chosen agent", async () => {
    routes["POST /api/tasks/presets/7/apply"] = () => answer({ status: "applied", tasks_created: 1, skipped: 0, already_applied: false });
    const dialog = await openPreset();
    expect(dialog).toHaveTextContent("Backs up at night");
    expect(dialog).toHaveTextContent("Backup");
    fireEvent.change(within(dialog).getByLabelText("Agent"), { target: { value: "tom" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add preset" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Nightly care: 1 routine added.");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls).toHaveBeenCalledWith("POST /api/tasks/presets/7/apply", JSON.stringify({ agent_name: "tom", timezone: localZone() }));
  });

  it("keeps the dialog and says the server's reason when it fails", async () => {
    routes["POST /api/tasks/presets/7/apply"] = () => answer({ error: "Preset not found or has no tasks" }, 404);
    const dialog = await openPreset();
    fireEvent.click(within(dialog).getByRole("button", { name: "Add preset" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Preset not found or has no tasks");
    fireEvent.click(within(dialog).getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("dialog", { name: "New routine" })).toBeInTheDocument();
  });

  it("keeps the newer list of agents when an older answer comes late", async () => {
    const waiting: ((list: unknown) => void)[] = [];
    routes["GET /api/agents"] = () => new Promise((r) => waiting.push((list) => r(answer(list))));
    const dialog = await openPreset(); // the app asked once, opening the dialog asked again
    expect(waiting).toHaveLength(2);
    waiting[1]!([{ name: "mira" }, { name: "tom" }]);
    await within(dialog).findByRole("option", { name: "tom" });
    fireEvent.change(within(dialog).getByLabelText("Agent"), { target: { value: "tom" } });
    await act(async () => waiting[0]!([{ name: "mira" }]));
    expect(within(dialog).getByLabelText("Agent")).toHaveValue("tom");
  });

  it("offers no preset while a routine is being saved", async () => {
    routes["POST /api/tasks"] = () => new Promise(() => {});
    render(<TasksApp windowId="w1" />);
    await screen.findByRole("button", { name: "Morning brief" });
    fireEvent.click(screen.getByRole("button", { name: "Add routine" }));
    const dialog = await screen.findByRole("dialog", { name: "New routine" });
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "Backup" } });
    fireEvent.change(within(dialog).getByLabelText("Schedule (cron)"), { target: { value: "0 3 * * *" } });
    fireEvent.change(within(dialog).getByLabelText("Command"), { target: { value: "create_backup" } });
    expect(within(dialog).getByRole("button", { name: "Nightly care" })).toBeEnabled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Add Routine" }));
    await waitFor(() => expect(within(dialog).getByRole("button", { name: "Nightly care" })).toBeDisabled());
  });

  it("cannot be added without an agent and says why", async () => {
    routes["GET /api/agents"] = () => answer({}, 500);
    const dialog = await openPreset();
    expect(dialog).toHaveTextContent("The agents could not be read.");
    expect(within(dialog).getByRole("button", { name: "Add preset" })).toBeDisabled();
  });

  it("names the result", () => {
    expect(presetResult(PRESET, { tasks_created: 2 })).toBe("Nightly care: 2 routines added.");
    expect(presetResult(PRESET, { tasks_created: 0, already_applied: true })).toBe("Nightly care was added for this agent before.");
    expect(presetResult(PRESET, { tasks_created: 1, skipped_cannot_run: 1 })).toBe("Nightly care: 1 routine added. 1 cannot run on this controller.");
  });
});

describe("Routines: editing and deleting", () => {
  it("names the open routine on its page", async () => {
    render(<TasksApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Morning brief" }));
    expect(within(screen.getByRole("main")).getByRole("heading", { name: "Morning brief" })).toBeInTheDocument();
  });

  it("keeps an agent that is not in the list any more", async () => {
    render(<TasksApp windowId="w1" />);
    fireEvent.contextMenu(await screen.findByRole("button", { name: "Morning brief" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Edit" }));
    expect(screen.getByLabelText("Agent (optional)")).toHaveValue("gone");
  });

  it("goes back to the list on the phone when the open routine is deleted", async () => {
    phone.on = true;
    vi.stubGlobal("innerWidth", 390);
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }));
    render(<TasksApp windowId="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Morning brief" }));
    // the bar above names it, the page does not repeat it
    expect(await screen.findByRole("button", { name: "Edit" })).toBeInTheDocument();
    expect(screen.queryAllByRole("heading", { name: "Morning brief", level: 2 })).toHaveLength(0);
    fireEvent.click(await screen.findByRole("button", { name: "Delete routine" }));
    routes["DELETE /api/tasks/1"] = () => answer({ status: "deleted" });
    routes["GET /api/tasks"] = () => answer([]);
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" }));
    await screen.findByText("No routine yet");
    const track = screen.getByTestId("mobile-split-view").firstElementChild as HTMLElement;
    await waitFor(() => expect(track.style.transform).toMatch(/^translateX\(0(px|%)?\)$/));
  });
});
