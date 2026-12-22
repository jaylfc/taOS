import { describe, it, expect } from "vitest";
import { cronPresets, describeCron, weeklyCron } from "../cronWords";

describe("cronWords", () => {
  it("presets_and_a_custom_pattern", () => {
    const presets = cronPresets();
    const weekly = presets.find((p) => p.id === "weekly");
    expect(weekly).toBeDefined();
    expect(weekly?.label.toLowerCase()).toContain("week");
    expect(weekly?.cron).toBe("0 9 * * 1");

    expect(weeklyCron(3, 14, 30)).toBe("30 14 * * 3");

    expect(describeCron("0 9 * * 1")).toMatch(/monday/i);
    expect(describeCron("0 9 * * 1")).toMatch(/UTC/);

    // Custom pattern falls back to showing the cron with UTC marker.
    const custom = describeCron("*/5 * * * *");
    expect(custom).toMatch(/UTC/);
    expect(custom).toContain("*/5 * * * *");
  });
});
