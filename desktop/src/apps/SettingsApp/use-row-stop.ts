import { useLayoutEffect, useState, type KeyboardEvent, type MouseEvent, type RefObject } from "react";
import type { MenuItem } from "@/components/ContextMenu";

const CONTROL = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex="0"]';

/** A row with a menu and nothing in it to tab to is a tab stop itself, so the
 *  menu can be opened without a pointer. With a control inside, that control is
 *  the stop and the menu key reaches the row from there. */
export function useRowStop(row: RefObject<HTMLElement | null>, menu: (() => MenuItem[]) | undefined, open: (e: MouseEvent<HTMLElement>) => void) {
  const [alone, setAlone] = useState(false);
  // after every draw: what the row holds and what its menu offers may change
  useLayoutEffect(() => {
    setAlone(!!menu && menu().length > 0 && !row.current?.querySelector(CONTROL));
  });
  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    // without a position the menu opens at the row
    open({ target: e.target, currentTarget: e.currentTarget, clientX: 0, clientY: 0, defaultPrevented: false, preventDefault: () => {} } as unknown as MouseEvent<HTMLElement>);
  };
  return { alone, onKeyDown };
}
