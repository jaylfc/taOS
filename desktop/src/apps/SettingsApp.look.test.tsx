import { describe, it, expect, beforeEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { DesktopSection } from "./SettingsApp/DesktopSection";
import { useLookStore, LOOK_STORAGE_KEY } from "@/stores/look-store";

describe("Settings Desktop and windows Look card", () => {
  beforeEach(() => {
    localStorage.clear();
    useLookStore.setState({ look: "glass" });
  });

  it("shows Glass and Classic buttons, reflects aria-pressed, and persists choice", () => {
    render(<DesktopSection />);
    const group = screen.getByRole("group", { name: "Look" });
    const glassBtn = within(group).getByRole("button", { name: "Glass" });
    const classicBtn = within(group).getByRole("button", { name: "Classic" });

    expect(glassBtn).toHaveAttribute("aria-pressed", "true");
    expect(classicBtn).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(classicBtn);
    expect(useLookStore.getState().look).toBe("classic");
    expect(localStorage.getItem(LOOK_STORAGE_KEY)).toBe("classic");
    expect(classicBtn).toHaveAttribute("aria-pressed", "true");
    expect(glassBtn).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(glassBtn);
    expect(useLookStore.getState().look).toBe("glass");
    expect(localStorage.getItem(LOOK_STORAGE_KEY)).toBe("glass");
  });
});
