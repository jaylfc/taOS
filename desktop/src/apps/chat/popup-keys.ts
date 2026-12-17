/**
 * Capture-phase key routing for the composer popups (#channel / :emoji: token
 * popup and the @mention popover). Both popups attach a capture-phase
 * `keydown` listener so Arrow/Enter/Tab/Escape belong to the popup while it is
 * open, never to the composer.
 *
 * Caveling re-review blocker (#4745): Alt+ArrowUp/ArrowDown is channel
 * navigation (MessagesApp's Alt+arrow handler). When a popup is open, its
 * capture-phase listener runs BEFORE that handler and would swallow the arrows
 * with preventDefault + stopPropagation, so channel nav never fires. The fix
 * is to let any modified arrow (Alt/Ctrl/Meta) fall through: the popup only
 * claims UNMODIFIED arrows. Shift is not a nav modifier, so shift+Enter still
 * picks.
 *
 * This is a pure function so the routing contract is unit-testable without
 * mounting MessagesApp (the same precedent as channelNavTarget / applyUnreadTick
 * in tick-nav.ts). The callers apply preventDefault/stopPropagation and the
 * state update only when this returns a non-null action.
 */

export interface PopupKeyEvent {
  key: string;
  altKey: boolean;
  ctrlKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
  preventDefault(): void;
  stopPropagation(): void;
}

export type PopupKeyAction =
  | { type: "move"; delta: 1 | -1 }
  | { type: "pick"; index: number }
  | { type: "dismiss" }
  | null;

/**
 * Decide what the open popup should do with a keydown, or null to let the event
 * fall through to the rest of the app (channel nav, caret movement, send).
 *
 * `selIndex` is the current selection index, returned untouched in a "pick"
 * action so the caller picks the highlighted candidate.
 */
export function popupKeyAction(
  e: PopupKeyEvent,
  _candidateCount: number,
  selIndex: number,
): PopupKeyAction {
  if (e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    return { type: "dismiss" };
  }
  // Any modified arrow belongs to the app (Alt+Arrow = channel nav, Ctrl/Meta
  // likewise), not to the popup. Only unmodified arrows are claimed.
  if (e.altKey || e.ctrlKey || e.metaKey) return null;
  if (e.key === "ArrowDown") {
    e.preventDefault();
    e.stopPropagation();
    return { type: "move", delta: 1 };
  }
  if (e.key === "ArrowUp") {
    e.preventDefault();
    e.stopPropagation();
    return { type: "move", delta: -1 };
  }
  if (e.key === "Enter" || e.key === "Tab") {
    e.preventDefault();
    e.stopPropagation();
    return { type: "pick", index: selIndex };
  }
  return null;
}
