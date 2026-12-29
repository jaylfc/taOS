import { render, screen, fireEvent } from "@testing-library/react";
import { GroupHeader } from "./GroupHeader";

describe("GroupHeader", () => {
  it("is a heading holding a button that says the name, count and whether it is open", () => {
    render(<GroupHeader title="Builders" count={3} tone="green" open />);
    expect(screen.getByRole("heading", { level: 3 })).toBeInTheDocument();
    const b = screen.getByRole("button", { name: "Builders, 3" });
    expect(b).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Builders").style.color).toBe("var(--color-shell-hue-green)");
  });

  it("asks to close and to open again", () => {
    const onOpenChange = vi.fn();
    const { rerender } = render(<GroupHeader title="B" open onOpenChange={onOpenChange} />);
    fireEvent.click(screen.getByRole("button"));
    expect(onOpenChange).toHaveBeenLastCalledWith(false);
    rerender(<GroupHeader title="B" open={false} onOpenChange={onOpenChange} />);
    expect(screen.getByRole("button")).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(screen.getByRole("button"));
    expect(onOpenChange).toHaveBeenLastCalledWith(true);
  });

  it("has a visible focus ring and a still arrow with reduced motion", () => {
    const { container } = render(<GroupHeader title="B" open />);
    expect(screen.getByRole("button").className).toContain("focus-visible:ring-2");
    expect(container.querySelector("svg")!.getAttribute("class")).toContain("motion-reduce:transition-none");
  });
});
