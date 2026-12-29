import { useState } from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import { PillTabs } from "./PillTabs";

const TABS = [{ id: "a", label: "Talk" }, { id: "b", label: "To do" }, { id: "c", label: "Files", panelId: "files-panel" }];

function Harness({ onSelect }: { onSelect: (id: string) => void }) {
  const [active, setActive] = useState("a");
  return <PillTabs label="Views" tabs={TABS} active={active} onSelect={(id) => { setActive(id); onSelect(id); }} />;
}

describe("PillTabs", () => {
  it("is a named tablist with one tab selected and in the tab order", () => {
    render(<PillTabs label="Views" tabs={TABS} active="b" onSelect={() => {}} />);
    expect(screen.getByRole("tablist", { name: "Views" })).toBeInTheDocument();
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((t) => t.getAttribute("aria-selected"))).toEqual(["false", "true", "false"]);
    expect(tabs.map((t) => t.tabIndex)).toEqual([-1, 0, -1]);
    expect(tabs[2]).toHaveAttribute("aria-controls", "files-panel");
    expect(tabs[0]).not.toHaveAttribute("aria-controls");
    expect(tabs[0]!.className).toContain("focus-visible:ring-2");
  });

  it("gives the tabs ids a panel can point back to", () => {
    render(<PillTabs id="agent" label="Views" tabs={TABS} active="a" onSelect={() => {}} />);
    expect(screen.getByRole("tab", { name: "To do" })).toHaveAttribute("id", "agent-tab-b");
  });

  it("moves with the arrow keys, Home and End, and wraps", () => {
    const onSelect = vi.fn();
    render(<Harness onSelect={onSelect} />);
    const press = (key: string) => fireEvent.keyDown(document.activeElement!, { key });
    screen.getByRole("tab", { name: "Talk" }).focus();
    for (const [key, name] of [["ArrowRight", "To do"], ["End", "Files"], ["ArrowRight", "Talk"], ["ArrowLeft", "Files"], ["Home", "Talk"]] as const) {
      press(key);
      expect(screen.getByRole("tab", { name })).toHaveFocus();
      expect(screen.getByRole("tab", { name })).toHaveAttribute("aria-selected", "true");
    }
    expect(onSelect).toHaveBeenCalledTimes(5);
  });

  /** jsdom has no layout: 100 px a tab in a 150 px bar. */
  function layoutTabs(width: (tab: HTMLElement) => number) {
    const spies = [
      vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockImplementation(function (this: HTMLElement) { return width(this); }),
      vi.spyOn(HTMLElement.prototype, "offsetLeft", "get").mockImplementation(function (this: HTMLElement) {
        let left = 0;
        for (let e = this.previousElementSibling; e; e = e.previousElementSibling) left += width(e as HTMLElement);
        return left;
      }),
      vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(150),
    ];
    return () => spies.forEach((s) => s.mockRestore());
  }

  it("keeps the chosen tab in view when the tabs change, and leaves the bar alone when they do not", () => {
    const undo = layoutTabs((t) => (t.textContent?.length ?? 0) * 10);
    const make = (first: string) => [{ id: "a", label: first }, { id: "b", label: "bbbbbbbbbb" }];
    const bar = (first: string) => <PillTabs label="Views" tabs={make(first)} active="b" onSelect={() => {}} />;
    const { rerender } = render(bar("aaaaa"));
    const list = screen.getByRole("tablist");
    expect(list.scrollLeft).toBe(0);
    rerender(bar("a".repeat(20)));
    expect(list.scrollLeft).toBe(150);
    list.scrollLeft = 20; // the person scrolls by hand; a parent re-render must not pull it back
    rerender(bar("a".repeat(20)));
    expect(list.scrollLeft).toBe(20);
    undo();
  });

  it("moves focus without scrolling the page, and brings the tab into view itself", () => {
    const undo = layoutTabs(() => 100);
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    render(<PillTabs label="Views" tabs={TABS} active="a" onSelect={() => {}} />);
    fireEvent.keyDown(screen.getByRole("tab", { name: "Talk" }), { key: "End" });
    expect(focus).toHaveBeenLastCalledWith({ preventScroll: true });
    // the owner has not moved `active` yet: the focused tab is still shown
    expect(screen.getByRole("tablist").scrollLeft).toBe(150);
    focus.mockRestore();
    undo();
  });

  it("keeps one tab reachable when none matches, and scrolls sideways inside its pill", () => {
    const { container } = render(<PillTabs label="Views" tabs={TABS} active="zz" onSelect={() => {}} />);
    expect(screen.getAllByRole("tab").map((t) => t.tabIndex)).toEqual([0, -1, -1]);
    expect(container.firstElementChild).toHaveClass("rounded-full", "max-w-full");
    expect(screen.getByRole("tablist")).toHaveClass("overflow-x-auto");
  });

  it("draws a line round the chosen pill: its fill alone hardly shows in light", () => {
    render(<PillTabs label="Views" tabs={TABS} active="b" onSelect={() => {}} />);
    // inside the pill, or the scrolling bar would cut it off
    expect(screen.getByRole("tab", { selected: true })).toHaveClass("ring-1", "ring-inset", "ring-shell-border-strong");
    expect(screen.getByRole("tab", { name: "Talk" })).not.toHaveClass("ring-1");
  });
});
