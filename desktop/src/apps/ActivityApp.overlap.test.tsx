import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ActivityApp } from "./ActivityApp";
import { activity, flush, NEVER, NEVER_BODY, open, section, stub } from "./activity/test-app";

// Reads that hang, come late or fail, filters, and the menu.

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const task = (id: string, status: string, capability = "chat") => ({
  task_id: id, capability, submitter: "alex", resource: "gpu0", status,
  elapsed_seconds: 5, started_at: null, completed_at: null,
});
const done = (n: number) => Array.from({ length: n }, (_, i) => task(`d${i}`, "complete"));
const TASKS = "/api/scheduler/tasks?limit=8";
const refresh = async () => {
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await flush();
};
const working = () => screen.queryByRole("region", { name: "Working on" });

describe("Working on", () => {
  it("keeps a running job that eight newer ones have pushed out of the recent list", async () => {
    const s = await open({
      [TASKS]: { tasks: done(8) },
      "/api/scheduler/tasks?limit=500": { tasks: [...done(8), task("old", "running", "image-generation")] },
    });
    await refresh();
    expect(within(working()!).getByText("Making a picture")).toBeInTheDocument();
    // and asks for the long list only while it is missing from the short one
    const short = s.count("/api/scheduler/tasks?limit=8");
    await refresh();
    expect(s.count("/api/scheduler/tasks?limit=8")).toBe(short);
  });

  it("is said to be old when the jobs can no longer be read", async () => {
    const s = await open();
    s.table[TASKS] = 500;
    await refresh();
    expect(within(working()!).getByRole("status")).toHaveTextContent("may be out of date");
    expect(section("Jobs")).toHaveTextContent("Last read:");
  });
});

describe("the reads beside the controller's", () => {
  it.each([
    ["/api/models/loaded", NEVER], ["/api/models/loaded", NEVER_BODY],
    ["/api/scheduler/stats", NEVER], [TASKS, NEVER_BODY],
  ])("do not hold back the readings: %s", async (url, how) => {
    await open({ [url]: how });
    expect(screen.queryByRole("status", { name: "Loading activity" })).not.toBeInTheDocument();
    expect(screen.getByText("62 %")).toBeInTheDocument();
  });

  it("are given up after a while, said, and asked again, never two at a time", async () => {
    vi.useFakeTimers();
    const s = await openFake({ "/api/models/loaded": NEVER });
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(s.count("/api/models/loaded")).toBe(1);
    await act(() => vi.advanceTimersByTimeAsync(14_000));
    expect(s.count("/api/models/loaded")).toBe(2);
    fireEvent.click(section("Models"));
    expect(screen.getByRole("alert")).toHaveTextContent("could not be read");
  });
});

/** As `open`, on a fake clock. */
async function openFake(over: Record<string, unknown>) {
  const s = stub(over);
  render(<ActivityApp windowId="w" />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  return s;
}

describe("late and failed answers", () => {
  it("shows an earlier good reading when the later request only failed", async () => {
    vi.useFakeTimers();
    let answer = () => {};
    let calls = 0;
    const s = stub({});
    const real = s.mock.getMockImplementation()!;
    s.mock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url !== "/api/activity") return real(url, init);
      if (++calls > 1) return { ok: false, status: 500, json: async () => ({}) };
      await new Promise<void>((r) => { answer = r; });
      return { ok: true, status: 200, json: async () => activity() };
    });
    render(<ActivityApp windowId="w" />);
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByRole("alert")).toHaveTextContent("error (500)");
    await act(async () => { answer(); });
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText("62 %")).toBeInTheDocument();
  });

  it("drops the old list of jobs when the scheduler is gone", async () => {
    const s = await open();
    s.table["/api/scheduler/tasks?limit=8"] = 503;
    await refresh();
    expect(working()).not.toBeInTheDocument();
  });

  it("drops the old job counts when the scheduler is gone", async () => {
    const s = await open();
    s.table["/api/scheduler/stats"] = 503;
    await refresh();
    fireEvent.click(section("Jobs"));
    expect(screen.getByText("The controller has no job scheduler.")).toBeInTheDocument();
  });
});

describe("a cancelled or unanswered touch", () => {
  const longPress = async (el: Element) => {
    fireEvent.pointerDown(el, { pointerType: "touch", clientX: 5, clientY: 5 });
    await act(() => vi.advanceTimersByTimeAsync(600));
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
  };

  it.each(["cancelled", "without a click"])("does not swallow the next Enter: %s", async (how) => {
    vi.useFakeTimers();
    await openFake({});
    const row = section("Models");
    await longPress(row);
    if (how === "cancelled") fireEvent.pointerCancel(row);
    else fireEvent.keyDown(row, { key: "Enter" });
    fireEvent.click(row);
    expect(screen.getByRole("region", { name: "Loaded models" })).toBeInTheDocument();
  });
});

const event = (seq: number, model: string, worker: string, kind: string) => ({
  seq, ts: Date.now() / 1000, event: kind, model, worker, backend: "ollama",
  duration_ms: null, tokens_in: null, tokens_out: null, token_rate: null, reason: null, detail: {},
});
const FEED = {
  "/api/activity/models?limit=200": {
    events: [event(1, "llama", "box", "model.load"), event(2, "qwen", "controller", "model.route")],
    event_types: ["model.load", "model.route"], count: 2,
  },
  "/api/cluster/workers": [{ name: "box", url: "http://box:1", status: "online", last_heartbeat: Date.now() / 1000, backends: [], capabilities: [] }],
};
const select = (name: string) => screen.getByRole("combobox", { name: `Filter by ${name}` }) as HTMLSelectElement;
const choose = async (name: string, value: string) => {
  fireEvent.change(select(name), { target: { value } });
  await flush();
};
const fromMenu = async (on: Element, item: string) => {
  fireEvent.contextMenu(on);
  fireEvent.click(screen.getByRole("menuitem", { name: item }));
  await flush();
};
const filters = () => ["worker", "model", "event type"].map((n) => select(n).value);
const narrow = async () => {
  fireEvent.click(section("Models"));
  await choose("worker", "box");
  await choose("event type", "model.load");
};

describe("showing the activity of one thing replaces the whole filter", () => {
  it("from a model on the first page", async () => {
    await open(FEED);
    await narrow();
    fireEvent.click(section("Now"));
    await fromMenu(within(screen.getByRole("region", { name: "In memory now" })).getByText("qwen"), "Show its activity");
    expect(filters()).toEqual(["", "qwen", ""]);
  });

  it("from a model on its own page", async () => {
    await open(FEED);
    await narrow();
    await fromMenu(within(screen.getByRole("region", { name: "Loaded models" })).getByText("qwen"), "Show its activity");
    expect(filters()).toEqual(["", "qwen", ""]);
  });

  it("from a device, and the focus stays in the app", async () => {
    await open(FEED);
    await narrow();
    await choose("model", "llama");
    fireEvent.click(section("Devices"));
    const device = screen.getByRole("listitem", { name: "box" });
    device.focus();
    await fromMenu(device, "Show its model activity");
    expect(filters()).toEqual(["box", "", ""]);
    expect(document.activeElement).not.toBe(document.body);
  });
});
