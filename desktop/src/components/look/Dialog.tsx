import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";
import { useFocusTrap } from "@/hooks/use-focus-trap";

export interface DialogProps {
  title: string;
  children?: ReactNode;
  /** The buttons, the main one last. */
  actions?: ReactNode;
  onClose: () => void;
  /** While its work runs, neither Escape nor a click outside closes it. */
  busy?: boolean;
  /** Name for a screen reader, when it is not the title. */
  label?: string;
  className?: string;
}

/** A question or a small form over the page. It holds the focus and gives it
 *  back; Escape and a click outside close it. */
export function Dialog({ title, children, actions, onClose, busy = false, label, className }: DialogProps) {
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  const now = useRef({ busy, onClose });
  now.current = { busy, onClose };
  useFocusTrap(box, true);

  // a pressed button that goes away would leave the focus outside the dialog
  useEffect(() => {
    if (document.activeElement === document.body) box.current?.focus();
  });
  useEffect(() => {
    // on the document: Escape must work wherever the focus went, and must not
    // also reach the app under the dialog
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.isComposing) return;
      e.preventDefault();
      e.stopPropagation();
      if (!now.current.busy) now.current.onClose();
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, []);

  return createPortal(
    <div
      className="fixed inset-0 z-[10002] flex items-center justify-center bg-shell-bg-deep/70 px-4 pb-[calc(env(safe-area-inset-bottom,0px)+16px)] pt-[calc(env(safe-area-inset-top,0px)+16px)]"
      onClick={(e) => { if (!busy && e.target === e.currentTarget) onClose(); }}
    >
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        aria-labelledby={label ? undefined : titleId}
        tabIndex={-1}
        className={cn(
          "flex max-h-full w-[26rem] max-w-full flex-col gap-4 rounded-3xl bg-shell-bg p-5 text-shell-text shadow-2xl outline-none ring-1 ring-shell-border-strong",
          className,
        )}
      >
        <h2 id={titleId} className="m-0 shrink-0 text-[17px] font-bold [overflow-wrap:anywhere]">{title}</h2>
        {/* what is long scrolls, the title and the buttons stay */}
        <div className="-mx-5 -my-1 flex min-h-0 flex-col gap-4 overflow-y-auto px-5 py-1">{children}</div>
        {actions && <div className="flex shrink-0 flex-wrap justify-end gap-2">{actions}</div>}
      </div>
    </div>,
    document.body,
  );
}
