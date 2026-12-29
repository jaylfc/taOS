import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { button, DAY, go, nav, open, press, user } from "./test-app";

afterEach(() => vi.unstubAllGlobals());

const UNSORTED = "Nothing has been sorted into sessions yet";
const names = () => nav().getAllByRole("button").map((b) => b.getAttribute("aria-label"));
const sortedDay = () => screen.getByText("Last sorted day").closest("li")!.textContent;

describe("Memory overview, what is not known", () => {
  it("calls a sort date that was not sent not known, not never", async () => {
    await open({ "/api/memory/catalog/stats": { total_sessions: 3, days_cataloged: 1 } });
    expect(sortedDay()).toContain("Not known");
    expect(screen.queryByText(UNSORTED)).toBeNull();
  });

  it("says never, and offers to sort, when the catalog says nothing was sorted", async () => {
    await open({ "/api/memory/catalog/stats": { total_sessions: 0, days_cataloged: 0, last_split_date: null } });
    expect(sortedDay()).toContain("Never");
    expect(screen.getByText(UNSORTED)).toBeTruthy();
  });

  it("offers no sorting when the service cannot sort", async () => {
    await open({
      "/api/memory/backend/capabilities": { capabilities: ["catalog"] },
      "/api/memory/catalog/stats": { total_sessions: 0, last_split_date: null },
    });
    expect(screen.queryByText(UNSORTED)).toBeNull();
    expect(screen.queryByRole("button", { name: "Look" })).toBeNull();
  });

  it("does not call the store empty when no count was sent", async () => {
    await open({ "/api/memory/stats": {}, "/api/memory/catalog/stats": { last_split_date: DAY } });
    expect(screen.queryByText(/Nothing is kept yet/)).toBeNull();
    expect(screen.getByText(/How much is kept is not known/)).toBeTruthy();
  });

  it("calls the store empty when both counts are zero", async () => {
    await open({
      "/api/memory/stats": { archive: { total_events: 0 } },
      "/api/memory/catalog/stats": { total_sessions: 0, last_split_date: null },
    });
    expect(screen.getByText(/Nothing is kept yet/)).toBeTruthy();
  });

  it("keeps a member's sessions shut through a failed refresh, until a read succeeds", async () => {
    const URL = "/api/memory/catalog/stats";
    const s = await open({ "/auth/status": user({ is_admin: false }), [URL]: 403 });
    const shut = () => {
      expect(screen.getByRole("heading", { level: 1, name: "Only an administrator sees the sessions" })).toBeTruthy();
      expect(names()).toEqual(["Overview", "How it works", "Agents", "Settings"]);
      expect(screen.queryByText("Last sorted day")).toBeNull();
      expect(screen.queryByText("The sessions could not be counted")).toBeNull();
    };
    shut();
    s.table[URL] = 500;
    await press(button("Refresh"));
    expect(s.count(URL)).toBe(2);
    shut();
    await go("Agents");
    expect(names()).not.toContain("Sessions");
  });

  it("opens a member's sessions again once a read succeeds", async () => {
    const URL = "/api/memory/catalog/stats";
    const s = await open({ "/auth/status": user({ is_admin: false }), [URL]: 403 });
    s.table[URL] = { total_sessions: 2, last_split_date: DAY };
    await press(button("Refresh"));
    expect(screen.getByRole("heading", { level: 1, name: "You can read the sessions" })).toBeTruthy();
    expect(names()).toContain("Sessions");
  });
});
