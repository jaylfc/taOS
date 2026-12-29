import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { button, DAY, flush, go, later, line, open, press, SESSION } from "./test-app";
import { shown } from "./words";

// The first of a month, UTC, on every run: yesterday is then in the month before.
// Set before anything is imported, as the table of answers reads the day then.
vi.hoisted(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-03-01T12:00:00Z"));
});
afterEach(() => vi.unstubAllGlobals());

const before = (n: number) => new Date(Date.parse(`${DAY}T12:00:00Z`) - n * 86_400_000).toISOString().slice(0, 10);
const dayButton = (day: string) => document.querySelector<HTMLButtonElement>(`[data-day="${day}"]`)!;
/** The calendar shows one month; go back to the one that holds the day. */
const pick = async (day: string) => {
  if (!dayButton(day)) await press(button("Previous month"));
  await press(dayButton(day));
};
const type = async (text: string) => {
  fireEvent.change(screen.getByRole("searchbox", { name: "Search sessions" }), { target: { value: text } });
  await flush();
};
const searchUrl = (q: string) => `/api/memory/catalog/search?q=${encodeURIComponent(q)}`;

describe("Memory sessions", () => {
  it("shows today's sessions and reads one as plain text", async () => {
    const s = await open({
      "/api/memory/catalog/session/7/context": { ...SESSION, archive_lines: [
        line("mira", "<img src=x onerror=alert(1)> **bold**"), "not json at all", line("", "my password: hunter2secret"),
      ] },
    });
    await go("Sessions");
    expect(screen.getByText(/09:05 to 09:47 UTC · planning/)).toBeTruthy();
    await press(button(/^Backup plan/));
    expect(screen.getByText("<img src=x onerror=alert(1)> **bold**")).toBeTruthy();
    expect(document.querySelector("img[src=x]")).toBeNull();
    expect(screen.getByText("Nothing readable in this event.")).toBeTruthy();
    expect(screen.queryByText("not json at all")).toBeNull();
    expect(document.body.textContent).not.toContain("hunter2secret");
    expect(screen.getByText("my password: [hidden]")).toBeTruthy();
    expect(window.location.href).not.toContain("Backup");
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain("office");
    expect(s.sent("POST")).toEqual([]);
    await press(button("All sessions"));
    expect(screen.queryByText("Nothing readable in this event.")).toBeNull();
  });

  it("cuts a very long event and shows at most 100", async () => {
    const lines = Array.from({ length: 130 }, (_, i) => line("", i ? `event ${i}` : "word ".repeat(400_000)));
    await open({ "/api/memory/catalog/session/7/context": { ...SESSION, archive_lines: lines } });
    await go("Sessions");
    await press(button(/^Backup plan/));
    const items = screen.getByRole("list", { name: "Events" }).querySelectorAll("li");
    expect(items).toHaveLength(100);
    expect(items[0]!.textContent!.length).toBeLessThan(4100);
    expect(screen.getByText("Only the first 100 events are shown.")).toBeTruthy();
    expect(shown("a".repeat(5_000_000))).toHaveLength(4003);
  });

  it("chooses a day with the pointer and with the keys, never a later one", async () => {
    const past = before(1);
    const s = await open({ [`/api/memory/catalog/date/${past}`]: [] });
    await go("Sessions");
    const now = dayButton(DAY);
    now.focus();
    fireEvent.keyDown(now, { key: "ArrowRight" });
    await flush();
    expect(document.activeElement).toBe(dayButton(DAY));
    fireEvent.keyDown(now, { key: "ArrowLeft" });
    await flush();
    expect(document.activeElement).toBe(dayButton(past));
    await press(dayButton(past));
    expect(s.count(`/api/memory/catalog/date/${past}`)).toBe(1);
    expect(screen.getByRole("heading", { name: "Yesterday" })).toBeTruthy();
    expect(screen.getByText("No sessions on this day")).toBeTruthy();
  });

  it("drops an answer for a day that has been left", async () => {
    const slow = later();
    const past = before(1);
    await open({ [`/api/memory/catalog/date/${DAY}`]: slow.promise, [`/api/memory/catalog/date/${past}`]: [] });
    await go("Sessions");
    await pick(past);
    slow.done([SESSION]);
    await flush();
    expect(screen.queryByText("Backup plan for the studio")).toBeNull();
    expect(screen.getByText("No sessions on this day")).toBeTruthy();
  });

  it("searches, counts, says where it stops, and drops a late search", async () => {
    const slow = later();
    const many = Array.from({ length: 20 }, (_, i) => ({ ...SESSION, id: 100 + i, topic: `Printer ${i}` }));
    await open({ [searchUrl("old")]: slow.promise, [searchUrl("printer")]: many });
    await go("Sessions");
    await type("old");
    await press(button("Search"));
    await type("printer");
    await press(button("Search"));
    slow.done([{ ...SESSION, topic: "Stale" }]);
    await flush();
    expect(screen.queryByText("Stale")).toBeNull();
    expect(screen.getByRole("heading", { name: "20 matches" })).toBeTruthy();
    expect(screen.getByText("The first 20 matches are shown.")).toBeTruthy();
    await press(button("Clear"));
    expect(screen.getByRole("heading", { name: "Today" })).toBeTruthy();
  });

  it("says a failed read and offers to try again, never as an empty day", async () => {
    const s = await open({ [`/api/memory/catalog/date/${DAY}`]: 500 });
    await go("Sessions");
    expect(screen.getByRole("alert").textContent).toContain("The sessions could not be read");
    expect(screen.queryByText("No sessions on this day")).toBeNull();
    s.table[`/api/memory/catalog/date/${DAY}`] = [SESSION];
    await press(button("Try again"));
    expect(screen.getByText("Backup plan for the studio")).toBeTruthy();
  });

  it("offers on a right-click what a session row can do", async () => {
    await open();
    await go("Sessions");
    fireEvent.contextMenu(button(/^Backup plan/));
    await press(screen.getByRole("menuitem", { name: "Read Backup plan for the studio" }));
    expect(screen.getByRole("region", { name: "Session" })).toBeTruthy();
  });
});
