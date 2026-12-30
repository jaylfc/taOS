process.env.TZ = "Europe/London";
import { describe, expect, it } from "vitest";
import { attendees, timesOf, blank, withValue } from "./form";
import { buildGrid } from "./grid-model";
import { layoutColumns, layoutLanes } from "./layout";
import { toneOf } from "./model";
import { instantIn, isoLocal, rowsFor, wallIn } from "./time";

describe("clock changes", () => {
  it("has one row less when the clocks go forward and one twice when they go back", () => {
    expect(rowsFor(["2027-03-28"])).toHaveLength(23);
    expect(rowsFor(["2027-10-31"])).toHaveLength(25);
    const week = buildGrid(["2027-03-27", "2027-03-28"], [], []);
    expect(week.missing).toEqual([[], [1]]);
  });
  it("writes the offset of the day", () => {
    expect(isoLocal(new Date(2027, 2, 29, 9).getTime())).toBe("2027-03-29T09:00:00+01:00");
  });
  it("reads and writes another zone's clock", () => {
    const at = Date.parse("2027-01-10T12:00:00Z");
    expect(instantIn(wallIn(at, "America/New_York"), "America/New_York")).toBe(at);
    expect(new Date(wallIn(at, "America/New_York")).toISOString()).toContain("07:00");
  });
});

describe("placing", () => {
  it("puts overlapping events side by side", () => {
    const spans = [{ from: 10, to: 11, column: 0, columns: 1 }, { from: 10.5, to: 11.5, column: 0, columns: 1 }, { from: 14, to: 15, column: 0, columns: 1 }];
    layoutColumns(spans, 0.5);
    expect(spans.map((s) => [s.column, s.columns])).toEqual([[0, 2], [1, 2], [0, 1]]);
  });
  it("stacks all-day bars in lanes", () => {
    const spans = [{ from: 0, to: 3, column: 0, columns: 1 }, { from: 2, to: 4, column: 0, columns: 1 }, { from: 3, to: 5, column: 0, columns: 1 }];
    expect(layoutLanes(spans)).toBe(2);
  });
});

describe("the editor's values", () => {
  it("keeps a person's answer and takes new ones as pending", () => {
    expect(attendees("Sam Carter <sam@example.org>, alex@example.org, Kim", [{ name: "Sam Carter", email: "sam@example.org", status: "accepted" }])).toEqual([
      { name: "Sam Carter", email: "sam@example.org", status: "accepted" },
      { name: "", email: "alex@example.org", status: "pending" },
      { name: "Kim", email: "", status: "pending" },
    ]);
  });
  it("ends an all-day event the day after its last day", () => {
    const f = { ...blank("2026-12-29", "2026-01-01", []), allDay: true, endDate: "2026-12-31" };
    expect(timesOf(f)).toEqual({ startDate: "2026-12-29", endDate: "2027-01-01" });
    expect(withValue(f, "date", "2027-01-05").endDate).toBe("2027-01-07");
  });
  it("refuses an end before the start", () => {
    expect(timesOf({ ...blank("2026-12-29", "x", []), end: "08:00" })).toBe("The end is before the start.");
  });
  it("takes a stored colour as one of the theme's hues", () => {
    expect([toneOf("#3b82f6"), toneOf("#2b7d3b"), toneOf("#6d4fd6"), toneOf("#888888")]).toEqual(["blue", "green", "purple", "grey"]);
  });
});
