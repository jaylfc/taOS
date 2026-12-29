import { render, screen, fireEvent } from "@testing-library/react";
import { Plus, Tag } from "lucide-react";
import { SideList } from "./SideList";

describe("SideList", () => {
  it("is a named column: title, one button, search and content; 336 wide, all of a phone", () => {
    const onAction = vi.fn();
    render(
      <SideList title="Agents" actionIcon={Plus} actionLabel="New agent" onAction={onAction} query="" onQueryChange={() => {}}>
        <p>rows</p>
      </SideList>,
    );
    const side = screen.getByRole("region", { name: "Agents" });
    expect(side).toHaveClass("w-[336px]", "max-md:w-full");
    expect(screen.getByRole("heading", { level: 2, name: "Agents" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "New agent" }));
    expect(onAction).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("searchbox", { name: "Search Agents" })).toBeInTheDocument();
    expect(screen.getByText("rows")).toBeInTheDocument();
  });

  it("has an optional second button that says when a filter is on, and can do without search", () => {
    const onFilter = vi.fn();
    const { rerender } = render(
      <SideList title="Agents" filterIcon={Tag} filterLabel="Filter by label" onFilter={onFilter} filterActive query="" onQueryChange={() => {}} />,
    );
    const f = screen.getByRole("button", { name: "Filter by label" });
    expect(f).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(f);
    expect(onFilter).toHaveBeenCalledTimes(1);
    rerender(<SideList title="Agents" />);
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
