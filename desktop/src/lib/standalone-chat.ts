/**
 * Standalone chat PWA host detection.
 *
 * The taOS talk pop-out (chat-main.tsx) mounts ChatStandalone inside AppShell
 * and renders NO window host: a window opened through the process store there
 * is invisible (nothing renders windows). ChatStandalone therefore marks the
 * document with `data-standalone-chat="1"` on mount, and the shared agent
 * launch helper checks that attribute before opening a window. When the mark
 * is present the launch deep-links to the desktop shell (`/desktop?app=...`)
 * instead, where a window host does render it -- the same cross-surface
 * pattern ChatStandalone's own tab switching uses.
 *
 * The attribute (not a PWA display-mode query) is the right signal: the
 * standalone chat is served from the same origin and can run in a browser
 * tab, where `display-mode: standalone` is false even though no window host
 * exists.
 */

const ATTR = "data-standalone-chat";

/** True when the standalone chat PWA has marked the document. */
export function isStandaloneChatHost(): boolean {
  if (typeof document === "undefined") return false;
  return document.documentElement.getAttribute(ATTR) === "1";
}

/** Test seam: force the standalone-chat host state on or off. */
export function setStandaloneChatHost(on: boolean): void {
  if (typeof document === "undefined") return;
  if (on) document.documentElement.setAttribute(ATTR, "1");
  else document.documentElement.removeAttribute(ATTR);
}