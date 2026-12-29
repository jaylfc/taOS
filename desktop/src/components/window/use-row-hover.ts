import { useEffect, useRef, useState } from "react";

// Is the pointer over this row? The islands row lets the pointer through
// between its pills, so the row itself never gets a mouseenter there: the
// position is compared with the row's box instead. A window lying on top of the
// row keeps its own pointer.
export function useRowHover<T extends HTMLElement>(enabled: boolean) {
  const ref = useRef<T | null>(null);
  // Where the pointer is, kept while the hook is off too: a window can lose
  // the focus under a pointer that does not move.
  const last = useRef<{ x: number; y: number } | null>(null);
  const check = useRef<((target: EventTarget | null) => void) | null>(null);
  const [hovered, setHovered] = useState(false);

  useEffect(() => {
    const onPointer = (e: PointerEvent) => {
      last.current = { x: e.clientX, y: e.clientY };
      check.current?.(e.target);
    };
    const onLeave = () => {
      last.current = null;
      setHovered(false);
    };
    const root = document.documentElement;
    // pointerover as well: moving into an iframe ends the pointermove events.
    window.addEventListener("pointermove", onPointer, { passive: true });
    window.addEventListener("pointerover", onPointer, { passive: true });
    root.addEventListener("pointerleave", onLeave);
    return () => {
      window.removeEventListener("pointermove", onPointer);
      window.removeEventListener("pointerover", onPointer);
      root.removeEventListener("pointerleave", onLeave);
    };
  }, []);

  useEffect(() => {
    if (!enabled) return;
    check.current = (target) => {
      const row = ref.current;
      const at = last.current;
      if (!row || !at) return;
      const box = row.getBoundingClientRect();
      const inside = at.x >= box.left && at.x < box.right && at.y >= box.top && at.y < box.bottom;
      const own = row.closest<HTMLElement>(".react-draggable");
      const hit = target instanceof Element ? target.closest<HTMLElement>(".react-draggable") : null;
      const covered = !!own && !!hit && hit !== own && Number(hit.style.zIndex) > Number(own.style.zIndex);
      setHovered(inside && !covered);
    };
    if (last.current) check.current(document.elementFromPoint?.(last.current.x, last.current.y) ?? null);
    return () => {
      check.current = null;
      setHovered(false);
    };
  }, [enabled]);

  return [ref, hovered] as const;
}
