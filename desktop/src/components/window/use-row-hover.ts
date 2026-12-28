import { useEffect, useRef, useState } from "react";

// Is the pointer over this row? The islands row lets the pointer through
// between its pills, so the row itself never gets a mouseenter there: the
// position is compared with the row's box instead. A window lying on top of the
// row keeps its own pointer.
export function useRowHover<T extends HTMLElement>(enabled: boolean) {
  const ref = useRef<T | null>(null);
  const [hovered, setHovered] = useState(false);

  useEffect(() => {
    if (!enabled) return;
    const onPointer = (e: PointerEvent) => {
      const row = ref.current;
      if (!row) return;
      const box = row.getBoundingClientRect();
      const inside =
        e.clientX >= box.left && e.clientX < box.right && e.clientY >= box.top && e.clientY < box.bottom;
      const own = row.closest<HTMLElement>(".react-draggable");
      const hit = e.target instanceof Element ? e.target.closest<HTMLElement>(".react-draggable") : null;
      const covered = !!own && !!hit && hit !== own && Number(hit.style.zIndex) > Number(own.style.zIndex);
      setHovered(inside && !covered);
    };
    const onLeave = () => setHovered(false);
    const root = document.documentElement;
    // pointerover as well: moving into an iframe ends the pointermove events.
    window.addEventListener("pointermove", onPointer, { passive: true });
    window.addEventListener("pointerover", onPointer, { passive: true });
    root.addEventListener("pointerleave", onLeave);
    return () => {
      window.removeEventListener("pointermove", onPointer);
      window.removeEventListener("pointerover", onPointer);
      root.removeEventListener("pointerleave", onLeave);
      setHovered(false);
    };
  }, [enabled]);

  return [ref, hovered] as const;
}
