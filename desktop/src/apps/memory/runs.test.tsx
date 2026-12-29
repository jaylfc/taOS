import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { button, flush, go, later, open, press, user } from "./test-app";

afterEach(() => vi.unstubAllGlobals());

describe("Memory sorting runs", () => {
  it("does not let an earlier sign-in's run end the one now running", async () => {
    const first = later(), second = later();
    const answers = [first.promise, second.promise];
    const s = await open({ "POST /api/memory/catalog/index": () => answers.shift() });
    const signIn = async (id: string) => {
      s.table["/auth/status"] = user({ id });
      fireEvent.focus(window);
      await flush();
    };
    await go("How it works");
    await press(button("Sort yesterday"));
    await signIn("2");
    await signIn("1");
    await go("How it works");
    await press(button("Sort yesterday"));
    expect(s.sent("POST")).toHaveLength(2);
    first.done({ split: { sessions_created: 1 } });
    await flush();
    expect((button("Sort yesterday") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Sorting now/, { selector: "p" })).toBeTruthy();
    second.done({ split: { sessions_created: 2 } });
    await flush();
    expect((button("Sort yesterday") as HTMLButtonElement).disabled).toBe(false);
  });

  it("promises only that the sessions of a sorted day are not cut again", async () => {
    await open({ "POST /api/memory/catalog/index": { split: { skipped: true, sessions_created: 2 }, enrich: { model: "qwen3:4b" } } });
    await go("How it works");
    expect(screen.getByText("A day already sorted keeps its sessions. Their titles may be written again.")).toBeTruthy();
    await press(button("Sort yesterday"));
    expect(screen.getByText(/1 already sorted, not cut again/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/left (alone|as they are)/);
  });
});
