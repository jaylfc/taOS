import { describe, it, expect, vi } from "vitest";
import { popupKeyAction, type PopupKeyEvent } from "../popup-keys";

function ev(overrides: Partial<PopupKeyEvent> = {}): PopupKeyEvent {
  return {
    key: "ArrowDown",
    altKey: false,
    ctrlKey: false,
    metaKey: false,
    shiftKey: false,
    preventDefault: vi.fn(),
    stopPropagation: vi.fn(),
    ...overrides,
  };
}

describe("popupKeyAction: popup capture-phase key routing", () => {
  it("routes a plain ArrowDown to move-down", () => {
    const e = ev({ key: "ArrowDown" });
    const action = popupKeyAction(e, 5, 1);
    expect(action).toEqual({ type: "move", delta: 1 });
    expect(e.preventDefault).toHaveBeenCalled();
    expect(e.stopPropagation).toHaveBeenCalled();
  });

  it("routes a plain ArrowUp to move-up", () => {
    const e = ev({ key: "ArrowUp" });
    const action = popupKeyAction(e, 5, 3);
    expect(action).toEqual({ type: "move", delta: -1 });
    expect(e.preventDefault).toHaveBeenCalled();
    expect(e.stopPropagation).toHaveBeenCalled();
  });

  it("routes Escape to dismiss", () => {
    const e = ev({ key: "Escape" });
    const action = popupKeyAction(e, 5, 0);
    expect(action).toEqual({ type: "dismiss" });
    expect(e.preventDefault).toHaveBeenCalled();
    expect(e.stopPropagation).toHaveBeenCalled();
  });

  it("routes Enter to pick", () => {
    const e = ev({ key: "Enter" });
    const action = popupKeyAction(e, 5, 2);
    expect(action).toEqual({ type: "pick", index: 2 });
    expect(e.preventDefault).toHaveBeenCalled();
    expect(e.stopPropagation).toHaveBeenCalled();
  });

  it("routes Tab to pick", () => {
    const e = ev({ key: "Tab" });
    const action = popupKeyAction(e, 5, 0);
    expect(action).toEqual({ type: "pick", index: 0 });
  });

  // The Caveling re-review blocker: Alt+ArrowUp/ArrowDown is channel
  // navigation. When a #/:/@ popup is open its capture-phase handler must NOT
  // swallow the arrows, or the channel-nav handler never sees them.
  it("does NOT handle Alt+ArrowDown (channel nav must win)", () => {
    const e = ev({ key: "ArrowDown", altKey: true });
    const action = popupKeyAction(e, 5, 0);
    expect(action).toBeNull();
    expect(e.preventDefault).not.toHaveBeenCalled();
    expect(e.stopPropagation).not.toHaveBeenCalled();
  });

  it("does NOT handle Alt+ArrowUp (channel nav must win)", () => {
    const e = ev({ key: "ArrowUp", altKey: true });
    const action = popupKeyAction(e, 5, 0);
    expect(action).toBeNull();
    expect(e.preventDefault).not.toHaveBeenCalled();
    expect(e.stopPropagation).not.toHaveBeenCalled();
  });

  it("does NOT handle Ctrl+ArrowDown", () => {
    const e = ev({ key: "ArrowDown", ctrlKey: true });
    expect(popupKeyAction(e, 5, 0)).toBeNull();
    expect(e.preventDefault).not.toHaveBeenCalled();
  });

  it("does NOT handle Meta+ArrowUp", () => {
    const e = ev({ key: "ArrowUp", metaKey: true });
    expect(popupKeyAction(e, 5, 0)).toBeNull();
    expect(e.preventDefault).not.toHaveBeenCalled();
  });

  it("still handles plain Enter even with shift held (shift+Enter is not nav)", () => {
    const e = ev({ key: "Enter", shiftKey: true });
    expect(popupKeyAction(e, 5, 1)).toEqual({ type: "pick", index: 1 });
  });

  it("ignores an unhandled key (plain letter)", () => {
    const e = ev({ key: "a" });
    expect(popupKeyAction(e, 5, 0)).toBeNull();
    expect(e.preventDefault).not.toHaveBeenCalled();
  });

  it("move delta is clamped by the caller (helper returns raw delta)", () => {
    // The helper returns the raw direction; clamping to the candidate count is
    // the caller's job (setTokenSel/setMentionSel already clamp).
    const e = ev({ key: "ArrowDown" });
    expect(popupKeyAction(e, 1, 0)).toEqual({ type: "move", delta: 1 });
  });
});
