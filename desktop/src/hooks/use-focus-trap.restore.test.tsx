import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { useFocusTrap } from "./use-focus-trap";

afterEach(cleanup);

function Trap({ active, controls = true, restoreTo }: {
  active: boolean; controls?: boolean; restoreTo?: () => HTMLElement | null;
}) {
  const panel = useRef<HTMLDivElement>(null);
  useFocusTrap(panel, active, restoreTo);
  return <div ref={panel} data-testid="panel" tabIndex={-1}>{controls && <button>Inside</button>}</div>;
}

const outside = (label: string) => screen.getByRole("button", { name: label });

describe("useFocusTrap with nothing to focus inside", () => {
  it("holds Tab and Shift+Tab on the container", () => {
    render(<Trap active controls={false} />);
    const panel = screen.getByTestId("panel");
    panel.focus();
    expect(fireEvent.keyDown(panel, { key: "Tab" })).toBe(false);
    expect(fireEvent.keyDown(panel, { key: "Tab", shiftKey: true })).toBe(false);
    expect(document.activeElement).toBe(panel);
  });

  it("leaves other keys alone, and Tab too when it is off", () => {
    const { rerender } = render(<Trap active controls={false} />);
    expect(fireEvent.keyDown(screen.getByTestId("panel"), { key: "a" })).toBe(true);
    rerender(<Trap active={false} controls={false} />);
    expect(fireEvent.keyDown(screen.getByTestId("panel"), { key: "Tab" })).toBe(true);
  });
});

describe("useFocusTrap giving the focus back", () => {
  const page = (active: boolean, restoreTo?: () => HTMLElement | null) => (
    <><button>Before</button><button>Now</button><Trap active={active} restoreTo={restoreTo} /></>
  );

  it("goes where the caller says", () => {
    const { rerender } = render(page(false, () => outside("Now")));
    outside("Before").focus();
    rerender(page(true, () => outside("Now")));
    expect(document.activeElement).toBe(outside("Inside"));
    rerender(page(false, () => outside("Now")));
    expect(document.activeElement).toBe(outside("Now"));
  });

  it("goes back to what had it when the caller has nothing to say", () => {
    const { rerender } = render(page(false, () => null));
    outside("Before").focus();
    rerender(page(true, () => null));
    rerender(page(false, () => null));
    expect(document.activeElement).toBe(outside("Before"));
  });

  it("does not start again when only the caller's function is new", () => {
    const { rerender } = render(page(true, () => null));
    outside("Now").focus();
    rerender(page(true, () => null));
    expect(document.activeElement).toBe(outside("Now"));
  });
});
