import { describe, it, expect, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { WindowFrame, framePillClass, parseFrameStyleDom } from "./WindowFrame";
import { useLookStore } from "@/stores/look-store";

// The window frame is the chrome around a window's content. Two styles ship:
// "islands" (default) floats the buttons, tabs and tools as separate pills
// above the window; "glass" renders the window as a pane of glass with the
// content laid into a card. hideInactiveIslands drops the unfocused window's
// pills to text-only.

function renderFrame(props: Partial<React.ComponentProps<typeof WindowFrame>> = {}) {
  return render(
    <WindowFrame
      frameStyle="islands"
      focused
      hideInactiveIslands={false}
      title="Files"
      appIsOurs
      onClose={() => {}}
      onMinimize={() => {}}
      onMaximize={() => {}}
      {...props}
    >
      <div data-testid="content">content</div>
    </WindowFrame>,
  );
}

describe("WindowFrame frame style", () => {
  beforeEach(() => {
    useLookStore.setState({ look: "glass", frameStyle: "islands", hideInactiveIslands: false });
  });

  it("defaults to islands when no frame style is given", () => {
    // parseFrameStyleDom mirrors the store default so a caller that passes
    // undefined still gets islands.
    expect(parseFrameStyleDom(undefined)).toBe("islands");
    expect(parseFrameStyleDom("glass")).toBe("glass");
    expect(parseFrameStyleDom("bogus")).toBe("islands");
  });

  it("islands style renders the title buttons as floating pills", () => {
    renderFrame({ frameStyle: "islands" });
    // The window root carries the islands frame attribute.
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-frame-style", "islands");
    // Buttons, tabs and tools float as separate pills (each island has a pill).
    const pills = screen.getAllByTestId("frame-island");
    expect(pills.length).toBeGreaterThanOrEqual(3);
  });

  it("glass style renders the window as a glass pane with a card body", () => {
    renderFrame({ frameStyle: "glass" });
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-frame-style", "glass");
    // The content sits in a card laid into the glass.
    expect(screen.getByTestId("frame-card")).toBeInTheDocument();
    // No floating islands in the glass frame.
    expect(screen.queryAllByTestId("frame-island")).toHaveLength(0);
  });

  it("focused window pills are full colour, unfocused are faded", () => {
    const { rerender } = renderFrame({ frameStyle: "islands", focused: true });
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-focused", "true");
    rerender(
      <WindowFrame
        frameStyle="islands"
        focused={false}
        hideInactiveIslands={false}
        title="Files"
        appIsOurs
        onClose={() => {}}
        onMinimize={() => {}}
        onMaximize={() => {}}
      >
        <div data-testid="content">content</div>
      </WindowFrame>,
    );
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-focused", "false");
  });

  it("hideInactiveIslands drops the unfocused window's pills to text-only", () => {
    renderFrame({ frameStyle: "islands", focused: false, hideInactiveIslands: true });
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-hide-inactive", "true");
    // With hide on and the window unfocused, the islands are text-only: no
    // pill background class on the button group.
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-islands-text-only", "true");
  });

  it("hideInactiveIslands keeps the focused window's pills as pills", () => {
    renderFrame({ frameStyle: "islands", focused: true, hideInactiveIslands: true });
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-islands-text-only", "false");
  });

  it("islands frame adds 48px of height for the floating row", () => {
    // The islands row reserves 48px (the card's "costs 48 px of height").
    expect(framePillClass("islands", true, false)).toContain("h-12");
  });

  it("glass frame folds our own apps' side list but keeps foreign apps slim", () => {
    const { rerender } = renderFrame({ frameStyle: "glass", appIsOurs: true });
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-app-is-ours", "true");
    expect(screen.getByTestId("frame-card").firstElementChild).toHaveAttribute(
      "data-glass-body",
      "folded",
    );
    rerender(
      <WindowFrame
        frameStyle="glass"
        focused
        hideInactiveIslands={false}
        title="Some web app"
        appIsOurs={false}
        onClose={() => {}}
        onMinimize={() => {}}
        onMaximize={() => {}}
      >
        <div data-testid="content">content</div>
      </WindowFrame>,
    );
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-app-is-ours", "false");
    expect(screen.getByTestId("frame-card").firstElementChild).toHaveAttribute(
      "data-glass-body",
      "slim",
    );
  });
});