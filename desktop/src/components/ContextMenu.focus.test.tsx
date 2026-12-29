import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { ContextMenu } from "./ContextMenu";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => false }));

const items = (second = "Get", off = false) => [
  { label: "Look closer", action: vi.fn() },
  { label: second, action: vi.fn(), disabled: off },
  { label: "Open website", action: vi.fn() },
];

describe("ContextMenu focus when its items are rebuilt", () => {
  it("stays on the chosen item", () => {
    const { rerender } = render(<ContextMenu x={1} y={1} items={items()} onClose={vi.fn()} />);
    screen.getByRole("menuitem", { name: "Open website" }).focus();
    rerender(<ContextMenu x={1} y={1} items={items()} onClose={vi.fn()} />);
    expect(screen.getByRole("menuitem", { name: "Open website" })).toHaveFocus();
  });

  it("stays on the same place when that item's words change", () => {
    const { rerender } = render(<ContextMenu x={1} y={1} items={items()} onClose={vi.fn()} />);
    screen.getByRole("menuitem", { name: "Get" }).focus();
    rerender(<ContextMenu x={1} y={1} items={items("Try again")} onClose={vi.fn()} />);
    expect(screen.getByRole("menuitem", { name: "Try again" })).toHaveFocus();
  });

  it("goes to the first item when the chosen one can no longer be used", () => {
    const { rerender } = render(<ContextMenu x={1} y={1} items={items()} onClose={vi.fn()} />);
    screen.getByRole("menuitem", { name: "Get" }).focus();
    rerender(<ContextMenu x={1} y={1} items={items("Get", true)} onClose={vi.fn()} />);
    expect(screen.getByRole("menuitem", { name: "Look closer" })).toHaveFocus();
  });
});
