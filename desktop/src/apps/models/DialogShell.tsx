import { useEffect, useRef, type ReactNode } from "react";
import { useFocusTrap } from "@/hooks/use-focus-trap";

/**
 * The overlay of a Models dialog. Focus goes in, Tab stays inside, Escape and a
 * click outside close it, and focus returns to what opened it.
 */
export function DialogShell({
  label,
  className,
  onClose,
  children,
}: {
  label: string;
  className: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useFocusTrap(ref, true);

  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    // Which side was last used. Focus can fall to the page itself (a focused
    // button that is disabled), and then only this tells whose Escape it is.
    let lastHere = true;
    const note = (e: Event) => {
      lastHere = ref.current?.contains(e.target as Node) ?? false;
    };
    const onKey = (e: KeyboardEvent) => {
      const box = ref.current;
      // A minimised window is inert: its dialog keeps what was typed.
      if (e.key !== "Escape" || !box || box.closest("[inert]")) return;
      const active = document.activeElement;
      if (active && active !== document.body ? box.contains(active) : lastHere) closeRef.current();
    };
    document.addEventListener("focusin", note, true);
    document.addEventListener("pointerdown", note, true);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("focusin", note, true);
      document.removeEventListener("pointerdown", note, true);
      window.removeEventListener("keydown", onKey);
    };
  }, []);

  return (
    <div ref={ref} className={className} onClick={onClose} role="dialog" aria-modal="true" aria-label={label}>
      {children}
    </div>
  );
}
