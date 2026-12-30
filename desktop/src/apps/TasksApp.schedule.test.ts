import { describe, it, expect } from "vitest";
import { describeSchedule } from "./TasksApp.schedule";

describe("describeSchedule", () => {
  it("describes common cron forms in plain words", () => {
    expect(describeSchedule("0 8 * * *")).toBe("Every day at 08:00");
    expect(describeSchedule("30 14 * * *")).toBe("Every day at 14:30");
    expect(describeSchedule("0 8 * * 1-5")).toBe("On weekdays at 08:00");
    expect(describeSchedule("15 9 * * 1-5")).toBe("On weekdays at 09:15");
    expect(describeSchedule("0 10 * * 1")).toBe("On Monday at 10:00");
    expect(describeSchedule("0 18 * * 5")).toBe("On Friday at 18:00");
    expect(describeSchedule("0 9 * * 0")).toBe("On Sunday at 09:00");
    expect(describeSchedule("*/5 * * * *")).toBe("Every 5 minutes");
    expect(describeSchedule("*/1 * * * *")).toBe("Every minute");
    expect(describeSchedule("0 */2 * * *")).toBe("Every 2 hours");
    expect(describeSchedule("0 */1 * * *")).toBe("Every hour");
    expect(describeSchedule("0 0 1 * *")).toBe("On day 1 of every month at 00:00");
  });

  it("returns null for forms it cannot describe", () => {
    expect(describeSchedule("0 8 * * 1,3,5")).toBeNull();
    expect(describeSchedule("0 8 1,15 * *")).toBeNull();
    expect(describeSchedule("not a cron")).toBeNull();
    expect(describeSchedule("")).toBeNull();
    expect(describeSchedule("* * * * *")).toBeNull();
    expect(describeSchedule("0 8 * * 1-5-7")).toBeNull();
  });
});
