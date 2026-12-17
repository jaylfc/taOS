import { render, screen, fireEvent } from "@testing-library/react";
import { renderHook, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  ShortcutProvider,
  useShortcuts,
  useShortcut,
  parseCombo,
  matchesEvent,
} from "./use-shortcut-registry";
import type { ReactNode } from "react";

function wrapper({ children }: { children: ReactNode }) {
  return <ShortcutProvider>{children}</ShortcutProvider>;
}

function makeFakeEvent(key: string, opts: { ctrl?: boolean; shift?: boolean; alt?: boolean; meta?: boolean } = {}) {
  return {
    key,
    ctrlKey: opts.ctrl ?? false,
    shiftKey: opts.shift ?? false,
    altKey: opts.alt ?? false,
    metaKey: opts.meta ?? false,
    preventDefault: vi.fn(),
    stopPropagation: vi.fn(),
  } as unknown as KeyboardEvent;
}

function ShortcutRegistrar({ combo, action, label, scope }: { combo: string; action: () => void; label: string; scope?: "system" | "app" | "overlay" }) {
  useShortcut(combo, action, label, scope);
  return null;
}

describe("parseCombo", () => {
  it("parses a simple key", () => {
    expect(parseCombo("k")).toEqual({ ctrl: false, shift: false, alt: false, key: "k" });
  });

  it("parses ctrl+key combo", () => {
    expect(parseCombo("Ctrl+K")).toEqual({ ctrl: true, shift: false, alt: false, key: "k" });
  });

  it("parses ctrl+shift+key combo", () => {
    expect(parseCombo("Ctrl+Shift+S")).toEqual({ ctrl: true, shift: true, alt: false, key: "s" });
  });

  it("parses ctrl+alt+key combo", () => {
    const result = parseCombo("ctrl+alt+delete");
    expect(result.ctrl).toBe(true);
    expect(result.alt).toBe(true);
    expect(result.key).toBe("delete");
  });
});

describe("matchesEvent", () => {
  it("matches a plain key press", () => {
    expect(matchesEvent(parseCombo("k"), makeFakeEvent("k"))).toBe(true);
  });

  it("does not match a different key", () => {
    expect(matchesEvent(parseCombo("k"), makeFakeEvent("j"))).toBe(false);
  });

  it("matches ctrl+key combo", () => {
    expect(matchesEvent(parseCombo("Ctrl+S"), makeFakeEvent("s", { ctrl: true }))).toBe(true);
  });

  it("does not match when ctrl is missing", () => {
    expect(matchesEvent(parseCombo("Ctrl+S"), makeFakeEvent("s"))).toBe(false);
  });

  it("uses metaKey as ctrl", () => {
    expect(matchesEvent(parseCombo("Ctrl+K"), makeFakeEvent("k", { meta: true }))).toBe(true);
  });

  it("requires shift when specified", () => {
    expect(matchesEvent(parseCombo("Ctrl+Shift+A"), makeFakeEvent("a", { ctrl: true }))).toBe(false);
  });

  it("does not match when extra modifier is pressed", () => {
    expect(matchesEvent(parseCombo("Ctrl+A"), makeFakeEvent("a", { ctrl: true, shift: true }))).toBe(false);
  });
});

describe("useShortcuts outside provider", () => {
  it("returns a no-op getAll and keyboardLockActive=false", () => {
    const { result } = renderHook(() => useShortcuts());
    expect(result.current.getAll()).toEqual([]);
    expect(result.current.keyboardLockActive).toBe(false);
  });
});

describe("useShortcuts inside provider", () => {
  it("returns empty list initially", () => {
    const { result } = renderHook(() => useShortcuts(), { wrapper });
    expect(result.current.getAll()).toEqual([]);
    expect(result.current.keyboardLockActive).toBe(false);
  });

  it("keyboardLockActive starts as false", () => {
    const { result } = renderHook(() => useShortcuts(), { wrapper });
    expect(result.current.keyboardLockActive).toBe(false);
  });
});

describe("shortcut registration", () => {
  it("registers a shortcut and getAll reflects it", () => {
    const action = vi.fn();
    let shortcutsRef: ReturnType<typeof useShortcuts> | null = null;

    function CaptureShortcuts() {
      shortcutsRef = useShortcuts();
      return null;
    }

    act(() => {
      render(
        <ShortcutProvider>
          <CaptureShortcuts />
          <ShortcutRegistrar combo="Ctrl+K" action={action} label="Test shortcut" scope="app" />
        </ShortcutProvider>
      );
    });

    expect(shortcutsRef).not.toBeNull();
    const all = shortcutsRef!.getAll();
    expect(all).toHaveLength(1);
    expect(all[0].combo).toBe("Ctrl+K");
    expect(all[0].scope).toBe("app");
  });

  it("keeps one stable registration with a stable id across re-renders", () => {
    const randomSpy = vi.spyOn(Math, "random");
    let shortcutsRef: ReturnType<typeof useShortcuts> | null = null;

    function CaptureShortcuts() {
      shortcutsRef = useShortcuts();
      return null;
    }

    const tree = (action: () => void) => (
      <ShortcutProvider>
        <CaptureShortcuts />
        <ShortcutRegistrar combo="Ctrl+K" action={action} label="Test shortcut" scope="app" />
      </ShortcutProvider>
    );

    const { rerender } = render(tree(vi.fn()));
    const first = shortcutsRef!.getAll();
    // The registry must hold a real, stable string id, not undefined and not
    // a per-render random suffix.
    expect(typeof first[0].id).toBe("string");
    expect(first[0].id.length).toBeGreaterThan(0);
    const firstId = first[0].id;
    for (let i = 0; i < 3; i++) {
      act(() => rerender(tree(vi.fn())));
    }

    const all = shortcutsRef!.getAll();
    expect(all).toHaveLength(1);
    // The id the registry holds is the same string across re-renders.
    expect(all[0].id).toBe(firstId);
    // The id must not be rebuilt from Math.random(): random is never called
    // while the provider lives (a per-render id would call it every render).
    expect(randomSpy).not.toHaveBeenCalled();
    randomSpy.mockRestore();
  });

  it("unregisters a shortcut on unmount", () => {
    const action = vi.fn();
    let shortcutsRef: ReturnType<typeof useShortcuts> | null = null;

    function CaptureShortcuts() {
      shortcutsRef = useShortcuts();
      return null;
    }

    const { rerender } = render(
      <ShortcutProvider>
        <CaptureShortcuts />
        <ShortcutRegistrar combo="Ctrl+X" action={action} label="Cut" />
      </ShortcutProvider>
    );

    expect(shortcutsRef!.getAll()).toHaveLength(1);

    act(() => {
      rerender(
        <ShortcutProvider>
          <CaptureShortcuts />
        </ShortcutProvider>
      );
    });

    expect(shortcutsRef!.getAll()).toHaveLength(0);
  });

  it("registers multiple shortcuts", () => {
    let shortcutsRef: ReturnType<typeof useShortcuts> | null = null;

    function CaptureShortcuts() {
      shortcutsRef = useShortcuts();
      return null;
    }

    act(() => {
      render(
        <ShortcutProvider>
          <CaptureShortcuts />
          <ShortcutRegistrar combo="Ctrl+A" action={vi.fn()} label="A" scope="system" />
          <ShortcutRegistrar combo="Ctrl+B" action={vi.fn()} label="B" scope="app" />
        </ShortcutProvider>
      );
    });

    const all = shortcutsRef!.getAll();
    expect(all).toHaveLength(2);
    const scopes = all.map((s: { scope: string }) => s.scope).sort();
    expect(scopes).toEqual(["app", "system"]);
  });

  it("defaults scope to system when not specified", () => {
    let shortcutsRef: ReturnType<typeof useShortcuts> | null = null;

    function CaptureShortcuts() {
      shortcutsRef = useShortcuts();
      return null;
    }

    act(() => {
      render(
        <ShortcutProvider>
          <CaptureShortcuts />
          <ShortcutRegistrar combo="Ctrl+Z" action={vi.fn()} label="Undo" />
        </ShortcutProvider>
      );
    });

    const all = shortcutsRef!.getAll();
    expect(all).toHaveLength(1);
    expect(all[0].scope).toBe("system");
  });
});

describe("shortcuts while typing in a text field", () => {
  function renderWithMaximizeShortcuts(field: ReactNode) {
    const maximize = vi.fn();
    const closeOverlay = vi.fn();
    render(
      <ShortcutProvider>
        <ShortcutRegistrar combo="Ctrl+F" action={maximize} label="Maximize/restore focused window" />
        <ShortcutRegistrar combo="Escape" action={closeOverlay} label="Close overlay" scope="overlay" />
        {field}
      </ShortcutProvider>
    );
    return { maximize, closeOverlay };
  }

  it.each([
    ["input", <input data-testid="field" />],
    ["textarea", <textarea data-testid="field" />],
    ["select", <select data-testid="field"><option>a</option></select>],
    ["contenteditable", <div data-testid="field" contentEditable>text</div>],
    ["contenteditable descendant", <div contentEditable><span data-testid="field">text</span></div>],
  ])("does not fire a combo pressed in a %s", (_name, field) => {
    const { maximize } = renderWithMaximizeShortcuts(field);
    const el = screen.getByTestId("field");
    el.focus();
    fireEvent.keyDown(el, { key: "f", ctrlKey: true });
    expect(maximize).not.toHaveBeenCalled();
  });

  it("still fires inside a contenteditable=false island of an editable region", () => {
    const { maximize } = renderWithMaximizeShortcuts(
      <div contentEditable><span contentEditable={false} data-testid="field">chip</span></div>,
    );
    const el = screen.getByTestId("field");
    fireEvent.keyDown(el, { key: "f", ctrlKey: true });
    expect(maximize).toHaveBeenCalledTimes(1);
  });

  it("leaves the browser default alone while typing in a field", () => {
    renderWithMaximizeShortcuts(<input data-testid="field" />);
    const el = screen.getByTestId("field");
    const event = new KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true });
    el.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(false);
  });

  it("fires the combo when the event does not come from a field", () => {
    const { maximize } = renderWithMaximizeShortcuts(<div data-testid="field">window</div>);
    const el = screen.getByTestId("field");
    fireEvent.keyDown(el, { key: "f", ctrlKey: true });
    expect(maximize).toHaveBeenCalledTimes(1);
  });

  it("still fires Escape pressed in a field", () => {
    const { maximize, closeOverlay } = renderWithMaximizeShortcuts(<textarea data-testid="field" />);
    const el = screen.getByTestId("field");
    el.focus();
    fireEvent.keyDown(el, { key: "Escape" });
    expect(closeOverlay).toHaveBeenCalledTimes(1);
    expect(maximize).not.toHaveBeenCalled();
  });
});

describe("shortcut guard only treats text-like inputs as text entry", () => {
  function renderWithFindShortcut(field: ReactNode) {
    const find = vi.fn();
    render(
      <ShortcutProvider>
        <ShortcutRegistrar combo="Ctrl+F" action={find} label="Find" />
        {field}
      </ShortcutProvider>
    );
    return { find };
  }

  it.each([
    ["checkbox", <input type="checkbox" data-testid="field" />],
    ["radio", <input type="radio" data-testid="field" />],
    ["button", <input type="button" data-testid="field" />],
    ["submit", <input type="submit" data-testid="field" />],
    ["reset", <input type="reset" data-testid="field" />],
    ["range", <input type="range" data-testid="field" />],
    ["color", <input type="color" data-testid="field" />],
    ["file", <input type="file" data-testid="field" />],
  ])("fires the combo when focus is on a %s input", (_name, field) => {
    const { find } = renderWithFindShortcut(field);
    const el = screen.getByTestId("field");
    el.focus();
    fireEvent.keyDown(el, { key: "f", ctrlKey: true });
    expect(find).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["text", <input type="text" data-testid="field" />],
    ["search", <input type="search" data-testid="field" />],
    ["email", <input type="email" data-testid="field" />],
    ["number", <input type="number" data-testid="field" />],
    ["date", <input type="date" data-testid="field" />],
    ["time", <input type="time" data-testid="field" />],
    ["missing type (defaults to text)", <input data-testid="field" />],
    ["unknown type (defaults to text)", <input type="not-a-real-type" data-testid="field" />],
  ])("does not fire the combo in a %s input", (_name, field) => {
    const { find } = renderWithFindShortcut(field);
    const el = screen.getByTestId("field");
    el.focus();
    fireEvent.keyDown(el, { key: "f", ctrlKey: true });
    expect(find).not.toHaveBeenCalled();
  });
});
