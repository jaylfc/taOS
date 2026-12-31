import { describe, it, expect, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { WindowFrame } from "./WindowFrame";
import { useLookStore } from "@/stores/look-store";

// Structural checks for the window frame. The real-browser behaviour (drag by
// the title row, the three buttons clicking, no "tools" label, content that
// does not jump on focus change, long content scrolling) is covered by
// tests/window-frame.spec.ts, which drives the real Window in Chromium. This
// file checks the frame's own decisions: which style renders what, the islands
// row height, the text-only state, and that the frame uses the shared Glass.

function renderFrame(props: Partial<React.ComponentProps<typeof WindowFrame>> = {}) {
  return render(
    <WindowFrame
      frameStyle="islands"
      focused
      hideInactiveIslands={false}
      title="Files"
      iconName="folder"
      onClose={() => {}}
      onMinimize={() => {}}
      onMaximize={() => {}}
      {...props}
    >
      <div data-testid="content">content</div>
    </WindowFrame>,
  );
}

describe("WindowFrame", () => {
  beforeEach(() => {
    useLookStore.setState({ look: "glass", frameStyle: "islands", hideInactiveIslands: false });
  });

  it("islands style renders floating glass islands and a content box", () => {
    renderFrame({ frameStyle: "islands" });
    const frame = screen.getByTestId("window-frame");
    expect(frame).toHaveAttribute("data-frame-style", "islands");
    // The buttons and the app icon + name float as separate glass islands.
    expect(screen.getByTestId("frame-island-buttons")).toBeInTheDocument();
    expect(screen.getByTestId("frame-island-title")).toBeInTheDocument();
    // One scroll container for the content.
    expect(screen.getByTestId("frame-content")).toBeInTheDocument();
  });

  it("glass style renders a glass pane with a card body", () => {
    renderFrame({ frameStyle: "glass" });
    const frame = screen.getByTestId("window-frame");
    expect(frame).toHaveAttribute("data-frame-style", "glass");
    // The pane is the shared Glass surface.
    expect(screen.getByTestId("frame-glass-pane")).toBeInTheDocument();
    expect(screen.getByTestId("frame-content")).toBeInTheDocument();
    // No floating islands in the glass frame.
    expect(screen.queryByTestId("frame-island-buttons")).not.toBeInTheDocument();
  });

  it.each([["islands", "frame-content"], ["glass", "frame-glass-pane"]] as const)(
    "%s: a line in the accent colour, strongest on the window in use, none when it fills the screen", (frameStyle, part) => {
      const line = () => screen.getByTestId(part).className.split(/\s+/).filter((c) => c.startsWith("outline"));
      const { unmount } = renderFrame({ frameStyle, focused: true });
      expect(line()).toEqual(["outline-2", "outline-accent"]);
      unmount();
      const second = renderFrame({ frameStyle, focused: false });
      expect(line()).toEqual(["outline-2", "outline-accent/55"]);
      second.unmount();
      renderFrame({ frameStyle, maximized: true });
      expect(line()).toEqual([]);
    });

  it("the islands row is always 48px (h-12) so content does not jump", () => {
    renderFrame({ frameStyle: "islands", focused: true });
    const row = screen.getByTestId("frame-island-buttons").parentElement!;
    expect(row.className).toContain("h-12");
  });

  it("an unfocused window with hide-inactive on shows only the app name", () => {
    renderFrame({ frameStyle: "islands", focused: false, hideInactiveIslands: true });
    const frame = screen.getByTestId("window-frame");
    expect(frame).toHaveAttribute("data-islands-text-only", "true");
    // The title island drops to text only (point 4 of bus 16761): no pane,
    // no rim, no blur, marked so the CSS can strip the glass surface.
    expect(screen.getByTestId("frame-island-title")).toHaveAttribute("data-text-only", "true");
    expect(screen.getByTestId("frame-island-title")).toHaveTextContent("Files");
    // The buttons island stays MOUNTED but hidden (opacity 0, out of the
    // flow), so keyboard focus is never unmounted out from under the user
    // (point 6 of bus 16761). It must not be visible or interactive.
    const buttons = screen.getByTestId("frame-island-buttons");
    expect(buttons.className).toContain("opacity-0");
    expect(buttons.className).toContain("pointer-events-none");
  });

  it("a focused window with hide-inactive on keeps both islands full", () => {
    renderFrame({ frameStyle: "islands", focused: true, hideInactiveIslands: true });
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-islands-text-only", "false");
    const title = screen.getByTestId("frame-island-title");
    expect(title).not.toHaveAttribute("data-text-only", "true");
    expect(title.className).not.toContain("opacity-0");
    expect(screen.getByTestId("frame-island-buttons").className).not.toContain("opacity-0");
  });

  it("a focused window keeps its buttons island even with hide-inactive on", () => {
    renderFrame({ frameStyle: "islands", focused: true, hideInactiveIslands: true });
    expect(screen.getByTestId("window-frame")).toHaveAttribute("data-islands-text-only", "false");
    expect(screen.getByTestId("frame-island-buttons")).toBeInTheDocument();
  });

  it("the three window buttons are present in both styles", () => {
    const { unmount } = renderFrame({ frameStyle: "islands" });
    expect(screen.getByRole("button", { name: "Close window" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Minimize window" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Maximize window" })).toBeInTheDocument();
    unmount();
    renderFrame({ frameStyle: "glass" });
    expect(screen.getByRole("button", { name: "Close window" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Minimize window" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Maximize window" })).toBeInTheDocument();
  });

  it("never renders a literal 'tools' label", () => {
    renderFrame({ frameStyle: "islands" });
    expect(screen.queryByText("tools")).not.toBeInTheDocument();
  });
});