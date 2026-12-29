import { useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useFocusTrap } from "@/hooks/use-focus-trap";

/** The Store's question dialog: holds the focus, Escape and a click outside
 *  decline it, and the focus goes back when it closes. */
export function StoreDialog({ label, title, submitting = false, error = null, onDismiss, actions, children }: {
  label: string;
  title: string;
  submitting?: boolean;
  error?: string | null;
  onDismiss: () => void;
  actions: ReactNode;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useFocusTrap(ref, true);
  return createPortal(
    <div
      className="fixed inset-0 z-[10002] flex items-center justify-center bg-shell-bg-deep/70 p-4"
      onClick={(e) => { if (!submitting && e.target === e.currentTarget) onDismiss(); }}
      onKeyDown={(e) => { if (!submitting && e.key === "Escape") onDismiss(); }}
    >
      <div ref={ref} role="dialog" aria-modal="true" aria-label={label} className="flex max-h-full w-[26rem] max-w-full flex-col gap-4 overflow-y-auto rounded-3xl bg-shell-bg p-5 shadow-2xl ring-1 ring-shell-border-strong">
        <h2 className="m-0 text-[17px] font-bold text-shell-text [overflow-wrap:anywhere]">{title}</h2>
        {children}
        {error && <p role="alert" className="m-0 text-[13px] text-shell-danger">{error}</p>}
        <div className="flex flex-wrap justify-end gap-2">{actions}</div>
      </div>
    </div>,
    document.body,
  );
}
