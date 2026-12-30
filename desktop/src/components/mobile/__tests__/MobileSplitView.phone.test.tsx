import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MobileSplitView } from "../MobileSplitView";

beforeEach(() => {
  // the setup's own answer is "no match", a wide window
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: true, media: query, onchange: null,
    addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  }));
  vi.stubGlobal("innerWidth", 390);
});
afterEach(() => vi.unstubAllGlobals());

describe("MobileSplitView on a phone", () => {
  it("writes the page's name and the way back in the theme's colours, not in fixed ones", () => {
    render(
      <MobileSplitView list={<p>list</p>} detail={<p>detail</p>} selectedId="a" onBack={() => {}} listTitle="Files" detailTitle="My Files" />,
    );
    expect(screen.getByText("My Files").style.color).toBe("var(--color-shell-text)");
    const back = screen.getByRole("button", { name: "Back to Files" });
    expect(back.style.color).toBe("");
    expect(back.className).toContain("text-accent-strong");
  });
});
