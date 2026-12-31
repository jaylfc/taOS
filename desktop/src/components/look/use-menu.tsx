import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type MouseEvent, type PointerEvent, type TouchEvent } from "react";
import { ContextMenu, type MenuItem } from "@/components/ContextMenu";

/** Windows sends the browser's own menu when the menu key is let go; by then
 *  the focus is in our menu, so it is stopped on the document, once. */
function stopBrowserMenuOfKey() {
  const stop = (e: Event) => {
    e.preventDefault();
    e.stopPropagation();
  };
  const released = (e: KeyboardEvent) => {
    if (e.key === "ContextMenu") setTimeout(end); // the menu event comes right after
  };
  const end = () => {
    document.removeEventListener("contextmenu", stop, true);
    document.removeEventListener("keyup", released, true);
    window.removeEventListener("blur", end);
  };
  document.addEventListener("contextmenu", stop, true);
  document.addEventListener("keyup", released, true);
  window.addEventListener("blur", end);
}

const TEXT_FIELD = "input, textarea, select, [contenteditable='true']";

/** One menu for right-click, the menu key and a long press. Spread `bind` on
 *  the thing and render `node`; closing gives the focus back. A text field
 *  keeps the browser's own menu. A visible "More" button calls `openFrom`
 *  with itself: the menu opens under it. */
export function useMenu(items: () => MenuItem[]) {
  const [open, setOpen] = useState<{ x: number; y: number; items: MenuItem[] } | null>(null);
  const opener = useRef<HTMLElement | null>(null);
  const press = useRef<{ timer: ReturnType<typeof setTimeout>; x: number; y: number } | null>(null);
  const held = useRef(false);

  const cancel = () => {
    if (press.current) clearTimeout(press.current.timer);
    press.current = null;
  };
  useEffect(() => cancel, []);

  const show = (x: number, y: number) => {
    const list = items();
    if (list.length === 0) return;
    if (!open) opener.current = document.activeElement as HTMLElement | null;
    setOpen({ x, y, items: list });
  };
  // a dialog opened from the thing is its child in React, not on the page
  const ours = (e: { target: EventTarget; currentTarget: HTMLElement }) =>
    e.currentTarget.contains(e.target as Node) && !(e.target as Element).closest(TEXT_FIELD);

  const bind = {
    onContextMenu: (e: MouseEvent<HTMLElement>) => {
      if (e.defaultPrevented || !ours(e)) return;
      e.preventDefault();
      cancel();
      // the menu key gives no position: open at the thing itself
      const box = e.currentTarget.getBoundingClientRect();
      show(e.clientX || box.left + 16, e.clientY || box.top + 16);
    },
    onKeyDown: (e: ReactKeyboardEvent<HTMLElement>) => {
      if (e.key !== "ContextMenu" && !(e.shiftKey && e.key === "F10")) return;
      if (e.defaultPrevented) return; // a thing inside this one opened its own
      if (!ours(e as unknown as { target: EventTarget; currentTarget: HTMLElement })) return;
      e.preventDefault();
      if (e.key === "ContextMenu" && !e.repeat) stopBrowserMenuOfKey();
      cancel();
      const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
      show(box.left + 16, box.top + 16);
    },
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      held.current = false;
      if (e.pointerType !== "touch" || !ours(e)) return;
      const { clientX: x, clientY: y } = e;
      cancel();
      press.current = { x, y, timer: setTimeout(() => { held.current = true; show(x, y); }, 500) };
    },
    onPointerMove: (e: PointerEvent<HTMLElement>) => {
      if (press.current && Math.hypot(e.clientX - press.current.x, e.clientY - press.current.y) > 10) cancel();
    },
    onPointerUp: cancel,
    onPointerCancel: () => {
      cancel();
      held.current = false;
    },
    // a long press that got no click must not swallow a later Enter
    onKeyDownCapture: () => {
      held.current = false;
    },
    // letting go must not send the mouse events that would close the menu again
    onTouchEnd: (e: TouchEvent<HTMLElement>) => {
      if (!held.current) return;
      held.current = false;
      e.preventDefault();
    },
    onClickCapture: (e: MouseEvent<HTMLElement>) => {
      if (!held.current) return;
      held.current = false;
      e.preventDefault();
      e.stopPropagation();
    },
  };

  const node = open && (
    <ContextMenu x={open.x} y={open.y} items={open.items} onClose={() => { setOpen(null); opener.current?.focus(); }} />
  );
  const openFrom = (button: HTMLElement) => {
    const box = button.getBoundingClientRect();
    show(box.left, box.bottom);
  };
  return { bind, node, openFrom };
}
