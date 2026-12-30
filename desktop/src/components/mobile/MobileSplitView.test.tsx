import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MobileSplitView } from "./MobileSplitView";

afterEach(() => vi.unstubAllGlobals());

it("survives the change between the narrow and the wide layout", () => {
  const media = { matches: true, change: () => {} };
  vi.stubGlobal("innerWidth", 390);
  vi.stubGlobal("matchMedia", () => ({
    get matches() { return media.matches; },
    addEventListener: (_: string, f: () => void) => { media.change = f; },
    removeEventListener: () => {},
  }));
  render(<MobileSplitView list={<p>list</p>} detail={<p>detail</p>} selectedId="1" onBack={() => {}} listTitle="Things" />);
  expect(screen.getByTestId("mobile-split-view")).toBeInTheDocument();
  for (const narrow of [false, true]) {
    media.matches = narrow;
    act(() => media.change());
    expect(screen.queryByTestId("mobile-split-view") !== null).toBe(narrow);
    expect(screen.getByText("detail")).toBeInTheDocument();
  }
  // a pane that was scrolled into view does not push the open one away
  const box = screen.getByTestId("mobile-split-view");
  box.scrollLeft = 80;
  act(() => { box.dispatchEvent(new Event("scroll")); });
  expect(box.scrollLeft).toBe(0);
});
