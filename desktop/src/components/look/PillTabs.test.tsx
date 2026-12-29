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

  it("keeps one tab reachable when none matches, and scrolls sideways inside its pill", () => {
    const { container } = render(<PillTabs label="Views" tabs={TABS} active="zz" onSelect={() => {}} />);
    expect(screen.getAllByRole("tab").map((t) => t.tabIndex)).toEqual([0, -1, -1]);
    expect(container.firstElementChild).toHaveClass("rounded-full", "max-w-full");
    expect(screen.getByRole("tablist")).toHaveClass("overflow-x-auto");
  });
});
