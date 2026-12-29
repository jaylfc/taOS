import { render, screen, fireEvent } from "@testing-library/react";
import { Plus } from "lucide-react";
import { RoundButton } from "./RoundButton";

describe("RoundButton", () => {
  it("takes its name and its hover title from the required label", () => {
    render(<RoundButton icon={Plus} label="New agent" />);
    const b = screen.getByRole("button", { name: "New agent" });
    expect(b).toHaveAttribute("title", "New agent");
    expect(b).toHaveAttribute("type", "button");
    expect(b).toHaveClass("size-9", "max-md:size-11", "rounded-full");
  });

  it("is pressed, focused, disabled and can be primary", () => {
    const onClick = vi.fn();
    const { rerender } = render(<RoundButton icon={Plus} label="x" onClick={onClick} primary />);
    const b = screen.getByRole("button");
    fireEvent.click(b);
    expect(onClick).toHaveBeenCalledTimes(1);
    expect(b).toHaveClass("bg-accent");
    // on an accent fill a flush accent ring cannot be seen: it stands off the edge
    expect(b).toHaveClass("focus-visible:outline-solid", "focus-visible:outline-offset-2");
    rerender(<RoundButton icon={Plus} label="x" disabled />);
    expect(screen.getByRole("button")).toBeDisabled();
  });
});
