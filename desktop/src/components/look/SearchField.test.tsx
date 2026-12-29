import { render, screen, fireEvent } from "@testing-library/react";
import { SearchField } from "./SearchField";

describe("SearchField", () => {
  it("is a named search box, fully round, 38 high and 44 on a phone", () => {
    const { container } = render(<SearchField value="" onChange={() => {}} />);
    expect(screen.getByRole("searchbox", { name: "Search" })).toHaveAttribute("placeholder", "Search");
    expect(container.firstElementChild).toHaveClass("h-[38px]", "max-md:h-11", "rounded-full");
    expect(container.firstElementChild!.className).toContain("focus-within:ring-2");
    expect(screen.queryByRole("button", { name: "Clear search" })).toBeNull();
  });

  it("reports typing, clears with the cross and keeps the focus", () => {
    const onChange = vi.fn();
    render(<SearchField value="ba" onChange={onChange} label="Search files" />);
    const box = screen.getByRole("searchbox", { name: "Search files" });
    fireEvent.change(box, { target: { value: "bak" } });
    expect(onChange).toHaveBeenLastCalledWith("bak");
    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(onChange).toHaveBeenLastCalledWith("");
    expect(box).toHaveFocus();
  });

  it("empties on Escape and tells the owner", () => {
    const onChange = vi.fn();
    const onEscape = vi.fn();
    const { rerender } = render(<SearchField value="ba" onChange={onChange} onEscape={onEscape} />);
    const esc = () => fireEvent.keyDown(screen.getByRole("searchbox"), { key: "Escape" });
    expect(esc()).toBe(false); // handled: an outer dialog must not also close
    expect(onChange).toHaveBeenCalledWith("");
    rerender(<SearchField value="" onChange={onChange} onEscape={onEscape} />);
    expect(esc()).toBe(true); // nothing to empty: the key is left alone
    expect(onEscape).toHaveBeenCalledTimes(2);
  });

  it("leaves Escape to the input method while a word is being composed", () => {
    const onChange = vi.fn();
    const onEscape = vi.fn();
    render(<SearchField value="ni" onChange={onChange} onEscape={onEscape} />);
    fireEvent.keyDown(screen.getByRole("searchbox"), { key: "Escape", isComposing: true });
    expect(onChange).not.toHaveBeenCalled();
    expect(onEscape).not.toHaveBeenCalled();
  });

  it.each(["disabled", "readOnly"] as const)("cannot be emptied when %s", (prop) => {
    const onChange = vi.fn();
    render(<SearchField value="ba" onChange={onChange} {...{ [prop]: true }} />);
    expect(screen.queryByRole("button", { name: "Clear search" })).toBeNull();
    expect(fireEvent.keyDown(screen.getByRole("searchbox"), { key: "Escape" })).toBe(true);
    expect(onChange).not.toHaveBeenCalled();
  });
});
