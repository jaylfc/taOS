import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: vi.fn(() => true) }));

import { useIsMobile } from "@/hooks/use-is-mobile";
import { ContextMenu } from "./ContextMenu";

const items = Array.from({ length: 8 }, (_, i) => ({ label: `Entry ${i}`, action: () => {} }));
const show = () => render(<ContextMenu x={20} y={5000} items={items} onClose={() => {}} />);

afterEach(() => {
  cleanup();
  vi.mocked(useIsMobile).mockReturnValue(true);
});

describe("ContextMenu on a touch width", () => {
  it("makes every entry a 44px target and keeps the whole menu above the dock", () => {
    show();
    for (const entry of screen.getAllByRole("menuitem")) expect(entry.className).toContain("max-md:min-h-11");
    const menu = screen.getByRole("menu");
    expect(parseFloat(menu.style.top)).toBe(window.innerHeight - (8 * 44 + 12) - 96);
    expect(menu.className).toContain("max-md:overflow-y-auto");
    expect(menu.style.maxHeight).toBe(`${window.innerHeight - 16}px`);
  });

  it("stays as it was on a wide screen", () => {
    vi.mocked(useIsMobile).mockReturnValue(false);
    show();
    expect(parseFloat(screen.getByRole("menu").style.top)).toBe(window.innerHeight - (8 * 36 + 12) - 8);
  });
});
