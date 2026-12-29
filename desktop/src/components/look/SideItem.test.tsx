import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { Compass } from "lucide-react";
import { SideItem } from "./SideItem";

afterEach(() => cleanup());

describe("SideItem", () => {
  it("is named by its label alone, with the count as its description", () => {
    render(<SideItem icon={Compass} label="Apps" count={84} />);
    const row = screen.getByRole("button", { name: "Apps" });
    expect(row.getAttribute("aria-description")).toBe("84 items");
    expect(row.getAttribute("aria-current")).toBeNull();
  });

  it("marks the chosen row and answers a click", () => {
    const onClick = vi.fn();
    render(<SideItem icon={Compass} label="Discover" selected onClick={onClick} />);
    const row = screen.getByRole("button", { name: "Discover" });
    expect(row.getAttribute("aria-current")).toBe("page");
    fireEvent.click(row);
    expect(onClick).toHaveBeenCalledOnce();
  });
});
