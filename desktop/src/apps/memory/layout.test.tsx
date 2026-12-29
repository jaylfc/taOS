import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { button, go, open, press, SESSION } from "./test-app";

const room = (width: number) => vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(width);
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("Memory layout follows the room the page has", () => {
  const read = { "/api/memory/catalog/session/7/context": { ...SESSION, archive_lines: [] } };
  it("reads beside the list when there is room", async () => {
    room(1200);
    await open(read);
    await go("Sessions");
    await press(button(/^Backup plan/));
    expect(button("Close")).toBeTruthy();
    expect(screen.getByRole("searchbox", { name: "Search sessions" })).toBeTruthy();
  });
  it("reads in place of the list when there is not", async () => {
    room(900);
    await open(read);
    await go("Sessions");
    await press(button(/^Backup plan/));
    expect(button("All sessions")).toBeTruthy();
    expect(screen.queryByRole("searchbox", { name: "Search sessions" })).toBeNull();
  });
  it("shows the agents as a list, none opened, in a narrow window", async () => {
    room(600);
    await open();
    await go("Agents");
    expect(screen.queryByText("What it keeps")).toBeNull();
  });
});
