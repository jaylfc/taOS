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
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeRef.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div ref={ref} className={className} onClick={onClose} role="dialog" aria-modal="true" aria-label={label}>
      {children}
    </div>
  );
}
