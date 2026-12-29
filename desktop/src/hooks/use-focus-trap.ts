import { useEffect, useRef, type RefObject } from "react";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function getFocusableElements(container: HTMLElement | null): HTMLElement[] {
  if (!container) return [];
  return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE));
}

/** Keeps Tab inside `ref` while active, then gives the focus back: to what
 *  `restoreTo` names at that moment, else to what had it before. */
export function useFocusTrap(
  ref: RefObject<HTMLElement | null>, active: boolean, restoreTo?: () => HTMLElement | null,
) {
  const previousFocus = useRef<HTMLElement | null>(null);
  // a new function on every render must not start the trap again
  const target = useRef(restoreTo);
  useEffect(() => {
    target.current = restoreTo;
  });

  useEffect(() => {
    if (!active || !ref.current) return;

    previousFocus.current = document.activeElement as HTMLElement;
    const focusable = getFocusableElements(ref.current);
    if (focusable.length > 0) focusable[0]!.focus();

    const handler = (e: KeyboardEvent) => {
      if (e.key !== "Tab") return;
      const elements = getFocusableElements(ref.current);
      if (elements.length === 0) {
        // nothing to go to: stay on the container, not on the page behind it
        e.preventDefault();
        ref.current?.focus();
        return;
      }

      const first = elements[0]!;
      const last = elements[elements.length - 1]!;

      // The container itself may hold the focus: it counts as before the first.
      if (e.shiftKey && (document.activeElement === first || document.activeElement === ref.current)) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };

    const el = ref.current;
    el.addEventListener("keydown", handler);
    return () => {
      el.removeEventListener("keydown", handler);
      (target.current?.() ?? previousFocus.current)?.focus();
    };
  }, [ref, active]);
}
