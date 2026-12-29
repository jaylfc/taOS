import { screen, act, fireEvent, cleanup, within } from "@testing-library/react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { activity, BROKEN, flush, open, section } from "./activity/test-app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const region = (name: string) => screen.getByRole("region", { name });
const refresh = async () => {
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await flush();
};
const hot = (temp_c: number) => ({ "/api/activity": activity({ thermal: [{ name: "nvme", temp_c }] }) });

describe("Activity readings", () => {
  it("keeps a temperature of a part that has no line of its own", async () => {
    await open({ "/api/activity": activity({ thermal: [{ name: "cpu-thermal", temp_c: 48 }, { name: "npu-thermal", temp_c: 51 }] }) });
    expect(screen.queryByRole("region", { name: "NPU" })).toBeNull();
    expect(region("Temperatures")).toHaveTextContent(/npu-thermal 51.°C/);
  });

  it("puts that temperature in the NPU line when there is one", async () => {
    await open({ "/api/activity": activity({
      npu: { cores: [], freq_hz: null, type: "rknpu" },
      thermal: [{ name: "npu-thermal", temp_c: 51 }],
    }) });
    expect(region("NPU")).toHaveTextContent(/51.°C/);
    expect(screen.queryByRole("region", { name: "Temperatures" })).toBeNull();
  });

  it("still draws a rise above 100 degrees", async () => {
    const { table } = await open(hot(100));
    Object.assign(table, hot(115));
    await refresh();
    const line = region("Temperatures").querySelector("path[data-line]")!.getAttribute("d")!;
    const first = Number(line.match(/^M\S+ (\S+)/)![1]);
    const last = Number(line.split(" ").pop());
    expect(last).toBeLessThan(first);
  });

  it.each(["/api/models/loaded", "/api/scheduler/stats", "/api/scheduler/tasks?limit=8"])(
    "shows the readings when the answer of %s is cut off", async (url) => {
      await open({ [url]: BROKEN });
      expect(region("Memory")).toHaveTextContent("62 %");
      expect(screen.queryByText("Activity data unavailable")).toBeNull();
    });

  it.each([["fails", 500], ["is cut off", BROKEN]])("says so when a later model list %s, and keeps the last one", async (_how, answer) => {
    const { table } = await open();
    table["/api/models/loaded"] = answer;
    await refresh();
    expect(section("Models")).toHaveAccessibleDescription("Last read: 1 in memory");
    expect(within(region("In memory now")).getByRole("status")).toHaveTextContent("may be out of date");
    fireEvent.click(section("Models"));
    expect(region("Loaded models")).toHaveTextContent("qwen");
    expect(within(region("Loaded models")).getByRole("alert")).toHaveTextContent("could not be read");

    // an empty list is an answer: the warning goes
    table["/api/models/loaded"] = { loaded: [] };
    fireEvent.click(section("Now"));
    await refresh();
    expect(section("Models")).toHaveAccessibleDescription("Nothing in memory");
    fireEvent.click(section("Models"));
    expect(within(region("Loaded models")).queryByRole("alert")).toBeNull();
  });

  it("says the model list is old when the devices it came from could not be read again", async () => {
    const { table } = await open();
    table["/api/cluster/workers"] = 500;
    await refresh();
    expect(section("Models")).toHaveAccessibleDescription("Last read: 1 in memory");
  });
});

describe("Activity devices", () => {
  const row = (name: string, is_controller: boolean) =>
    ({ name, is_controller, url: "http://box.test", status: "online", backends: [], capabilities: [] });

  it.each([["local", true, "controller"], ["gpu-box", false, "gpu-box"], ["local", false, "local"]])(
    "asks for the events of %s (controller: %s) as %s", async (name, isController, asked) => {
      const { mock } = await open({ "/api/cluster/workers": [row(name, isController)] });
      fireEvent.click(section("Devices"));
      fireEvent.contextMenu(screen.getByRole("listitem", { name }));
      fireEvent.click(screen.getByRole("menuitem", { name: "Show its model activity" }));
      await flush();
      const urls = mock.mock.calls.map((c) => c[0]).filter((u) => u.startsWith("/api/activity/models?worker="));
      expect(urls).toEqual([`/api/activity/models?worker=${asked}&limit=200`]);
    });
});

describe("Activity menus from the keyboard", () => {
  const clipboard = (value: unknown) => Object.defineProperty(navigator, "clipboard", { value, configurable: true });
  afterEach(() => clipboard(undefined));

  it("lets every line with a menu take the focus and shows it", async () => {
    clipboard({ writeText: vi.fn() });
    await open();
    for (const name of ["Memory", "Temperatures"]) {
      const line = region(name);
      expect(line.className).toContain("focus-visible:ring-2");
      act(() => line.focus());
      expect(document.activeElement).toBe(line);
      // the menu key and Shift+F10 arrive as a contextmenu event at the focus, with no position
      fireEvent.contextMenu(document.activeElement!);
      expect(document.activeElement).toBe(screen.getByRole("menuitem", { name: "Copy reading" }));
      fireEvent.keyDown(document.activeElement!, { key: "Escape" });
      expect(document.activeElement).toBe(line);
    }
    // its name is already a button
    expect(region("Processor")).not.toHaveAttribute("tabindex");
  });

  it("adds no empty stop where there is no menu", async () => {
    clipboard(undefined);
    await open();
    expect(region("Memory")).not.toHaveAttribute("tabindex");
  });

  it("gives every row with a menu 44 px on a phone", async () => {
    await open({ "/api/activity/models?limit=200": { count: 1, event_types: [], events: [
      { seq: 1, ts: 1, event: "model.load", model: "qwen", worker: "controller", backend: "ollama", detail: {} },
    ] } });
    fireEvent.click(section("Models"));
    expect(screen.getByTestId("model-activity-row").className).toContain("max-md:min-h-11");
    fireEvent.click(section("Jobs"));
    expect(within(region("Recent jobs")).getByRole("listitem").className).toContain("max-md:min-h-11");
    fireEvent.click(section("Programs"));
    expect(screen.getByRole("row", { name: /ollama/ }).className).toContain("max-md:h-11");
  });
});
