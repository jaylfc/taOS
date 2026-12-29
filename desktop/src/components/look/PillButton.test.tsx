import { render, screen, fireEvent } from "@testing-library/react";
import { Plus } from "lucide-react";
import { PillButton } from "./PillButton";

describe("PillButton", () => {
  it("is a button named by its words, 36 px high and 44 on a phone", () => {
    render(<PillButton icon={Plus}>Invite</PillButton>);
    const b = screen.getByRole("button", { name: "Invite" });
    expect(b).toHaveAttribute("type", "button");
    expect(b).toHaveClass("h-9", "max-md:h-11", "rounded-full");
    expect(b.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("takes a fuller accessible name, a primary look and a danger look", () => {
    const { rerender } = render(<PillButton accessibleName="Reply: why">Reply</PillButton>);
    expect(screen.getByRole("button", { name: "Reply: why" })).toBeInTheDocument();
    rerender(<PillButton variant="primary">Go</PillButton>);
    expect(screen.getByRole("button")).toHaveClass("bg-accent", "text-on-accent", "focus-visible:outline-offset-2");
    rerender(<PillButton danger>Remove</PillButton>);
    expect(screen.getByRole("button")).toHaveClass("text-shell-danger");
  });

  it("can be pressed, disabled, focused, and keeps still with reduced motion", () => {
    const onClick = vi.fn();
    const { rerender } = render(<PillButton onClick={onClick}>Go</PillButton>);
    fireEvent.click(screen.getByRole("button"));
    expect(onClick).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button").className).toContain("focus-visible:ring-2");
    expect(screen.getByRole("button").className).toContain("motion-reduce:transition-none");
    rerender(<PillButton disabled onClick={onClick}>Go</PillButton>);
    fireEvent.click(screen.getByRole("button"));
    expect(onClick).toHaveBeenCalledTimes(1);
  });
});
