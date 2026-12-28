import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MacosDock } from "./MacosDock";
import { WindowsTaskbar } from "./WindowsTaskbar";
import { MobileDock } from "../mobile/MobileDock";
import { useLookStore } from "@/stores/look-store";

vi.mock("@/hooks/use-device-mode", () => ({
  useDeviceMode: vi.fn(() => "desktop"),
}));

import { useDeviceMode } from "@/hooks/use-device-mode";

const samplePinned = ["messages", "settings"];

describe("Docks in classic and glass look", () => {
  beforeEach(() => {
    localStorage.clear();
    useLookStore.setState({ look: "glass" });
    vi.mocked(useDeviceMode).mockReturnValue("desktop");
  });

  it("MacosDock keeps classic styling in classic look and renders data-glass in glass look", () => {
    const onAppClick = vi.fn();
    const onLaunchpadOpen = vi.fn();

    useLookStore.setState({ look: "classic" });
    const { rerender } = render(
      <MacosDock pinned={samplePinned} windows={[]} onAppClick={onAppClick} onLaunchpadOpen={onLaunchpadOpen} />,
    );
    const classicEl = screen.getByTestId("dock-variant-macos-dock");
    expect(classicEl.getAttribute("data-glass")).toBeNull();
    expect(classicEl.style.backgroundColor).toBe("var(--color-dock-bg)");

    useLookStore.setState({ look: "glass" });
    rerender(
      <MacosDock pinned={samplePinned} windows={[]} onAppClick={onAppClick} onLaunchpadOpen={onLaunchpadOpen} />,
    );
    const glassEl = screen.getByTestId("dock-variant-macos-dock");
    expect(glassEl.getAttribute("data-glass")).toBe("live");
    fireEvent.click(screen.getByRole("button", { name: "Launchpad" }));
    expect(onLaunchpadOpen).toHaveBeenCalledTimes(1);
  });

  it("WindowsTaskbar keeps classic styling in classic look and renders data-glass in glass look", () => {
    const onAppClick = vi.fn();
    const onLaunchpadOpen = vi.fn();

    useLookStore.setState({ look: "classic" });
    const { rerender } = render(
      <WindowsTaskbar pinned={samplePinned} windows={[]} onAppClick={onAppClick} onLaunchpadOpen={onLaunchpadOpen} />,
    );
    const classicEl = screen.getByTestId("dock-variant-windows-taskbar");
    expect(classicEl.getAttribute("data-glass")).toBeNull();
    expect(classicEl.style.backgroundColor).toBe("var(--color-dock-bg)");

    useLookStore.setState({ look: "glass" });
    rerender(
      <WindowsTaskbar pinned={samplePinned} windows={[]} onAppClick={onAppClick} onLaunchpadOpen={onLaunchpadOpen} />,
    );
    const glassEl = screen.getByTestId("dock-variant-windows-taskbar");
    expect(glassEl.getAttribute("data-glass")).toBe("live");
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(onLaunchpadOpen).toHaveBeenCalledTimes(1);
  });

  it("MobileDock renders data-glass without backdropFilter on phone and keeps all buttons working", () => {
    vi.mocked(useDeviceMode).mockReturnValue("mobile");
    const onOpenApp = vi.fn();
    const onToggleSwitcher = vi.fn();
    const onOpenLaunchpad = vi.fn();

    useLookStore.setState({ look: "glass" });
    render(
      <MobileDock
        onOpenApp={onOpenApp}
        onToggleSwitcher={onToggleSwitcher}
        onOpenLaunchpad={onOpenLaunchpad}
        activeAppId={null}
      />,
    );
    const toolbar = screen.getByRole("toolbar", { name: "Dock" });
    const glassEl = toolbar.querySelector("[data-glass]") as HTMLElement | null;
    expect(glassEl).not.toBeNull();
    expect(glassEl?.getAttribute("data-glass")).not.toBe("live");
    expect(glassEl?.style.backdropFilter || "").toBe("");

    fireEvent.click(screen.getByRole("button", { name: "All Apps" }));
    expect(onOpenLaunchpad).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "App Switcher" }));
    expect(onToggleSwitcher).toHaveBeenCalledTimes(1);
  });
});
