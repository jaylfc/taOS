import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, act, cleanup } from "@testing-library/react";
import { MobileDock } from "./MobileDock";
import { useLookStore } from "@/stores/look-store";
import { useTextEntryActive } from "@/hooks/use-text-entry-active";

function Shell({ mobile = true }: { mobile?: boolean }) {
  const typing = useTextEntryActive(mobile);
  return (
    <div>
      <input aria-label="email" type="text" />
      <MobileDock
        onOpenApp={() => {}}
        onToggleSwitcher={() => {}}
        onOpenLaunchpad={() => {}}
        activeAppId={null}
        hidden={typing}
      />
    </div>
  );
}

beforeEach(() => {
  vi.useFakeTimers();
  window.matchMedia = vi.fn().mockImplementation((q: string) => ({
    matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(),
  })) as unknown as typeof window.matchMedia;
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const dock = () => document.querySelector<HTMLElement>('[role="toolbar"]')!;

describe.each(["classic", "glass"] as const)("MobileDock while typing (%s)", (look) => {
  beforeEach(() => useLookStore.setState({ look }));

  it("is there by default", () => {
    render(<Shell />);
    expect(dock().style.display).toBe("flex");
  });

  it("is gone while a text field is focused, and returns after blur", () => {
    render(<Shell />);
    const input = screen.getByLabelText("email");
    act(() => { input.focus(); vi.advanceTimersByTime(150); });
    expect(dock().style.display).toBe("none");
    act(() => { input.blur(); vi.advanceTimersByTime(150); });
    expect(dock().style.display).toBe("flex");
  });

  it("is unaffected when the shell is not mobile (desktop)", () => {
    render(<Shell mobile={false} />);
    const input = screen.getByLabelText("email");
    act(() => { input.focus(); vi.advanceTimersByTime(150); });
    expect(dock().style.display).toBe("flex");
  });
});
