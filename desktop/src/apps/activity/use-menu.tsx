import { useCallback, useRef, useState, type MouseEvent, type PointerEvent, type ReactNode } from "react";
import { ContextMenu, type MenuItem } from "@/components/ContextMenu";

const HOLD_MS = 500;

export const copyItem = (label: string, text: string): MenuItem[] =>
  navigator.clipboard ? [{ label, action: () => void navigator.clipboard.writeText(text) }] : [];

/** One menu for right-click, the menu key and long press. */
export function useMenu() {
  const [open, setOpen] = useState<{ x: number; y: number; items: MenuItem[] } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const held = useRef(false);

  const show = useCallback((el: HTMLElement, x: number, y: number, items: MenuItem[]) => {
    if (!items.length) return;
    // the menu key gives no pointer position: open at the thing itself
    const box = el.getBoundingClientRect();
    from.current = document.activeElement as HTMLElement | null;
    setOpen({ x: x || box.left + 16, y: y || box.top + 16, items });
  }, []);

  const from = useRef<HTMLElement | null>(null);
  const close = useCallback(() => {
    setOpen(null);
    from.current?.focus();
  }, []);

  /** Opens under a button that is there to open it. */
  const openAt = (el: HTMLElement, items: MenuItem[]) => {
    const box = el.getBoundingClientRect();
    show(el, box.right - 200, box.bottom + 4, items);
  };

  const bind = (items: () => MenuItem[]) => {
    const stop = () => clearTimeout(timer.current);
    return {
      onContextMenu: (e: MouseEvent<HTMLElement>) => {
        e.preventDefault();
        e.stopPropagation();
        stop();
        show(e.currentTarget, e.clientX, e.clientY, items());
      },
      onPointerDown: (e: PointerEvent<HTMLElement>) => {
        held.current = false;
        if (e.pointerType !== "touch") return;
        const { currentTarget: el, clientX, clientY } = e;
        stop();
        timer.current = setTimeout(() => {
          held.current = true;
          show(el, clientX, clientY, items());
        }, HOLD_MS);
      },
      onPointerUp: stop,
      onPointerCancel: stop,
      onPointerLeave: stop,
      // the release after a long press is not also a click
      onClickCapture: (e: MouseEvent) => {
        if (!held.current) return;
        held.current = false;
        e.preventDefault();
        e.stopPropagation();
      },
    };
  };

  const menu: ReactNode = open && <ContextMenu x={open.x} y={open.y} items={open.items} onClose={close} />;
  return { bind, openAt, menu };
}

export type Menu = ReturnType<typeof useMenu>;
