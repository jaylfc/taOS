import { describe, it, expect, beforeEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { WindowFrameSection } from "./WindowFrameSection";
import { useLookStore } from "@/stores/look-store";

// The window-frame choice lives in Settings: Islands (default) or Glass frame,
// plus the hide-inactive-islands toggle. It writes the same look store the
// window chrome reads.

describe("Settings WindowFrameSection", () => {
  beforeEach(() => {
    localStorage.clear();
    useLookStore.setState({ look: "glass", frameStyle: "islands", hideInactiveIslands: false });
  });

  it("shows Islands and Glass frame buttons, reflects aria-pressed, persists choice", () => {
    render(<WindowFrameSection />);
    const group = screen.getByRole("group", { name: "Window frame" });
    const islandsBtn = within(group).getByRole("button", { name: "Islands" });
    const glassBtn = within(group).getByRole("button", { name: "Glass frame" });

    expect(islandsBtn).toHaveAttribute("aria-pressed", "true");
    expect(glassBtn).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(glassBtn);
    expect(useLookStore.getState().frameStyle).toBe("glass");
    expect(localStorage.getItem("taos-frame-style")).toBe("glass");
    expect(glassBtn).toHaveAttribute("aria-pressed", "true");

    fireEvent.click(islandsBtn);
    expect(useLookStore.getState().frameStyle).toBe("islands");
  });

  it("has a hide-inactive-islands toggle that persists", () => {
    render(<WindowFrameSection />);
    const toggle = screen.getByRole("switch", { name: /hide inactive/i });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(toggle);
    expect(useLookStore.getState().hideInactiveIslands).toBe(true);
    expect(localStorage.getItem("taos-hide-inactive-islands")).toBe("on");
    expect(toggle).toHaveAttribute("aria-checked", "true");
  });

  it("toggles hide-inactive from its visible label too", () => {
    render(<WindowFrameSection />);
    fireEvent.click(screen.getByText("Hide inactive window buttons"));
    expect(useLookStore.getState().hideInactiveIslands).toBe(true);
  });

  it("reflects a saved glass frame style on mount", () => {
    useLookStore.setState({ frameStyle: "glass" });
    render(<WindowFrameSection />);
    const group = screen.getByRole("group", { name: "Window frame" });
    expect(within(group).getByRole("button", { name: "Glass frame" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("offers hide-inactive only for Islands", () => {
    useLookStore.setState({ frameStyle: "glass" });
    render(<WindowFrameSection />);
    expect(screen.queryByRole("switch", { name: /hide inactive/i })).toBeNull();
  });

  it("is not shown in the classic look, which keeps its own title bar", () => {
    useLookStore.setState({ look: "classic" });
    render(<WindowFrameSection />);
    expect(screen.queryByRole("group", { name: "Window frame" })).toBeNull();
  });
});