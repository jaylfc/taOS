import { useRef, useState, type MouseEvent, type PointerEvent, type TouchEvent } from "react";
import { ContextMenu, type MenuItem } from "@/components/ContextMenu";

/** Right-click, the menu key and a long press open one menu; closing it puts
 *  the focus back where it was. */
export function useRowMenu(items: () => MenuItem[]) {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  const opener = useRef<HTMLElement | null>(null);
  const press = useRef<{ timer: ReturnType<typeof setTimeout>; x: number; y: number } | null>(null);
  const held = useRef(false);

  /** `row` is what was pressed: the focus goes back into it, whatever had it
   *  before (a right-click or a long press need not focus anything). */
  const open = (x: number, y: number, row: HTMLElement) => {
    if (!at) {
      const active = document.activeElement as HTMLElement | null;
      opener.current = active && row.contains(active) ? active : row.querySelector<HTMLElement>('button:not([tabindex="-1"])');
    }
    setAt({ x, y });
  };
  const cancel = () => {
    if (press.current) clearTimeout(press.current.timer);
    press.current = null;
  };

  const bind = {
    onContextMenu: (e: MouseEvent<HTMLElement>) => {
      e.preventDefault();
      cancel();
      // the menu key gives no position: open at the row
      const box = e.currentTarget.getBoundingClientRect();
      open(e.clientX || box.left + 16, e.clientY || box.top + 16, e.currentTarget);
    },
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      held.current = false;
      if (e.pointerType !== "touch") return;
      const { clientX: x, clientY: y, currentTarget: row } = e;
      cancel();
      press.current = { x, y, timer: setTimeout(() => { held.current = true; open(x, y, row); }, 500) };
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
    // letting go of a long press must not send the mouse events that would close the menu again
    onTouchEnd: (e: TouchEvent) => {
      if (!held.current) return;
      held.current = false;
      e.preventDefault();
    },
    // the click that ends a long press must not also act
    onClickCapture: (e: MouseEvent) => {
      if (!held.current) return;
      held.current = false;
      e.preventDefault();
      e.stopPropagation();
    },
  };

  // the row takes the focus back before an action runs, so what the action
  // opens knows where to return to
  const withRow = (list: MenuItem[]) => list.map((item) => ({ ...item, action: () => { opener.current?.focus(); item.action?.(); } }));

  const menu = at ? (
    <ContextMenu x={at.x} y={at.y} items={withRow(items())} onClose={() => { setAt(null); opener.current?.focus(); }} />
  ) : null;

  return { bind, menu };
}
