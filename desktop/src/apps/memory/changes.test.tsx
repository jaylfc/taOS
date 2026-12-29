import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { button, DAY, flush, go, later, open, press } from "./test-app";

afterEach(() => vi.unstubAllGlobals());

const set = async (label: string, value: string) => {
  fireEvent.change(screen.getByLabelText(label, { selector: "input,select" }), { target: { value } });
  await flush();
};
const yesterday = new Date(Date.parse(`${DAY}T12:00:00Z`) - 86_400_000).toISOString().slice(0, 10);
const DONE = { date: yesterday, split: { sessions_created: 3 }, enrich: { model: "qwen3:4b" }, crystallize: { skipped: true, reason: "tier < 2" } };

describe("Memory sorting", () => {
  it("sorts yesterday once, says it runs, and reports what happened", async () => {
    const slow = later();
    const s = await open({ "POST /api/memory/catalog/index": slow.promise });
    await go("How it works");
    fireEvent.click(button("Sort yesterday"));
    fireEvent.click(button("Sort yesterday"));
    await flush();
    expect(s.sent("POST")).toEqual([["/api/memory/catalog/index", { date: yesterday }]]);
    expect((button("Sort yesterday") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(`Sort ${yesterday}, running`)).toBeTruthy();
    await go("Overview");
    await go("How it works");
    expect((button("Sort yesterday") as HTMLButtonElement).disabled).toBe(true);
    slow.done(DONE);
    await flush();
    expect(screen.getByText("1 day, 3 sessions. Titles by qwen3:4b. No summaries: this controller is too small for them.")).toBeTruthy();
  });

  it("sends a range with no end as far as today", async () => {
    const s = await open({ "POST /api/memory/catalog/index": [DONE] });
    await go("How it works");
    await set("First day", "2026-01-05");
    await press(button("Sort the range of days"));
    expect(s.sent("POST")).toEqual([["/api/memory/catalog/index", { start_date: "2026-01-05", end_date: DAY }]]);
  });

  it("rebuilds every day, only after the question", async () => {
    const s = await open({ "POST /api/memory/catalog/rebuild": [{ split: { error: "boom" } }] });
    await go("How it works");
    await press(button("Rebuild..."));
    const dialog = screen.getByRole("dialog", { name: "Rebuild every day?" });
    expect(s.sent("POST")).toEqual([]);
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    await press(button("Rebuild..."));
    await press(within(screen.getByRole("dialog")).getByRole("button", { name: "Rebuild" }));
    expect(s.sent("POST")).toEqual([["/api/memory/catalog/rebuild", null]]);
    expect(screen.getByText("Rebuild every day, did not finish")).toBeTruthy();
  });

  it("does not call a sort failed when no answer came", async () => {
    await open({ "POST /api/memory/catalog/index": new Error("timeout") });
    await go("How it works");
    await press(button("Sort yesterday"));
    expect(screen.getByText(/may still be sorting/)).toBeTruthy();
  });
});

describe("Memory agents", () => {
  const URL = "/api/agents/mira/memory-config";

  it("offers no change over settings it could not read", async () => {
    const s = await open({ [URL]: 500 });
    await go("Agents");
    expect(screen.getByText("These settings could not be read, so they cannot be changed")).toBeTruthy();
    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.queryByRole("radio")).toBeNull();
    s.table[URL] = { strategy: "fast", layers: [] };
    await press(button("Try again"));
    expect(screen.getByRole("switch", { name: "Facts" })).toBeTruthy();
    expect(s.sent("PUT")).toEqual([]);
  });

  it("saves a change at once, merged into what was read", async () => {
    const s = await open({ [`PUT ${URL}`]: { strategy: "fast", layers: ["archive", "kg"], extra: 1 } });
    await go("Agents");
    await press(screen.getByRole("switch", { name: "Facts" }));
    expect(s.sent("PUT")).toEqual([[URL, { strategy: "fast", layers: ["archive", "kg"], extra: 1 }]]);
    expect(screen.getByRole("status").textContent).toContain("Saved.");
    expect(screen.getByRole("switch", { name: "Facts" }).getAttribute("aria-checked")).toBe("true");
  });

  it("says a change was not saved and shows the true value", async () => {
    await open({ [`PUT ${URL}`]: 500 });
    await go("Agents");
    await press(screen.getByRole("radio", { name: "Thorough" }));
    expect(screen.getByRole("alert").textContent).toContain("did not answer");
    expect(screen.getByRole("radio", { name: "Fast" }).getAttribute("aria-checked")).toBe("true");
  });

  it("keeps a late answer off another agent's page", async () => {
    const slow = later();
    await open({ [URL]: slow.promise });
    await go("Agents");
    await press(button("pip"));
    slow.done({ strategy: "fast", layers: ["kg"] });
    await flush();
    expect(screen.getByRole("switch", { name: "Facts" }).getAttribute("aria-checked")).toBe("false");
    expect(screen.getByText(/Nothing has been chosen yet/)).toBeTruthy();
  });
});

describe("Memory settings", () => {
  const save = () => button("Save settings") as HTMLButtonElement;

  it("builds the form from the schema and sends only what changed, within its limits", async () => {
    const s = await open({ "PUT /api/memory/settings": { retention_hot_threshold: 0.6 } });
    await go("Settings");
    expect(screen.getByText("Every day at 02:00")).toBeTruthy();
    expect((screen.getByLabelText("Api token") as HTMLInputElement).value).toBe("");
    expect(save().disabled).toBe(true);
    await set("Retention hot threshold", "7");
    expect(screen.getByText("Between 0 and 1.")).toBeTruthy();
    expect(save().disabled).toBe(true);
    await set("Retention hot threshold", "0.6");
    await press(save());
    expect(s.sent("PUT")).toEqual([["/api/memory/settings", { retention_hot_threshold: 0.6 }]]);
    expect(screen.getByText("Settings saved.")).toBeTruthy();
  });

  it("says a failed save and shows the true value again", async () => {
    await open({ "PUT /api/memory/settings": 500 });
    await go("Settings");
    await set("Retention hot threshold", "0.1");
    await press(save());
    expect(screen.getByRole("status").textContent).toContain("Shown now is what the controller has.");
    expect((screen.getByLabelText("Retention hot threshold") as HTMLInputElement).value).toBe("0.8");
  });

  it("says when the settings could not be read and draws no form", async () => {
    await open({ "/api/memory/settings": 500 });
    await go("Settings");
    expect(screen.getByText("The settings could not be read")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save settings" })).toBeNull();
  });

  it("shows and changes the memory model", async () => {
    const s = await open({ "PUT /api/memory/model": { model: "phi4" } });
    await go("Settings");
    await press(button("Change the memory model"));
    await press(within(screen.getByRole("dialog")).getByRole("button", { name: "phi4" }));
    expect(s.sent("PUT")).toEqual([["/api/memory/model", { model: "phi4" }]]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByText("Memory now uses phi4.")).toBeTruthy();
    s.table["PUT /api/memory/model"] = { model: null };
    await press(button("Use the built-in default model"));
    expect(s.sent("PUT")[1]).toEqual(["/api/memory/model", { clear: true }]);
  });

  it("says when choosing a model needs a newer memory service", async () => {
    await open({ "/api/memory/model": { model: null, supported: false } });
    await go("Settings");
    expect(screen.getByText("Choosing a memory model needs a newer memory service.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Change the memory model" })).toBeNull();
  });

  it("asks before pointing at another computer, says when nothing answers, and goes back", async () => {
    const s = await open({ "PUT /api/settings/memory-url": { url: "http://studio:7900", is_local: false, reachable: false } });
    await go("Settings");
    await press(button("Use a memory service on another computer"));
    const box = screen.getByLabelText("Address of the memory service") as HTMLInputElement;
    expect(box.value).toBe("");
    fireEvent.change(box, { target: { value: "studio" } });
    await press(button("Use this service"));
    expect(s.sent("PUT")).toEqual([]);
    fireEvent.change(box, { target: { value: "http://studio:7900" } });
    await press(button("Use this service"));
    expect(screen.getByText(/Saved, but nothing answers there/)).toBeTruthy();
    expect(screen.getAllByText("On studio").length).toBeGreaterThan(0);
    await press(button("Use this controller's memory service"));
    expect(s.sent("PUT")[1]).toEqual(["/api/settings/memory-url", { url: "http://localhost:7900" }]);
  });
});
