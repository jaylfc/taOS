import { render, screen } from "@testing-library/react";
import { GroupCard } from "./GroupCard";

describe("GroupCard", () => {
  it("is a named list in a filled rounded group, one item per row, hairlines between", () => {
    render(
      <GroupCard label="Who can use these files">
        <span>Alex</span>
        {false}
        <span>Sam</span>
      </GroupCard>,
    );
    const list = screen.getByRole("list", { name: "Who can use these files" });
    expect(list).toHaveClass("rounded-[20px]", "bg-shell-surface", "divide-y", "divide-shell-border");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
  });
});
