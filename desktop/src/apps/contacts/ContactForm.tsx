import { X } from "lucide-react";
import { useRef, useState, useEffect, useMemo } from "react";
import { useFocusTrap } from "@/hooks/use-focus-trap";
import { GroupCard, PillButton, Dialog } from "@/components/look";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { useProcessStore } from "@/stores/process-store";
import type { Contact } from "./types";

/** True when the key belongs to something else: another window in front of this
 *  one, or a field outside every window, such as the search of the launcher. */
function keyIsForAnother(e: KeyboardEvent, form: HTMLElement | null, windowId: string) {
  if (form?.closest("[inert]")) return true; // minimised
  if (useProcessStore.getState().windows.some((w) => w.focused && w.id !== windowId)) return true;
  const frame = form?.closest(".react-draggable, [data-app-window]");
  return !!frame && e.target !== document.body && !frame.contains(e.target as Node);
}

export function ContactForm({
  windowId,
  editing,
  isNew,
  onChange,
  onSave,
  onCancel,
}: {
  windowId: string;
  editing: Contact;
  isNew: boolean;
  onChange: (c: Contact) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  const isMobile = useIsMobile();
  const box = useRef<HTMLDivElement>(null);
  const initial = useRef(editing);
  const dirty = useMemo(
    () => JSON.stringify(initial.current) !== JSON.stringify(editing),
    [editing],
  );

  const [discardOpen, setDiscardOpen] = useState(false);
  useFocusTrap(box, !discardOpen);

  function saveOnEnter(e: React.KeyboardEvent) {
    // while a character is being composed, Enter only confirms it
    if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
    e.preventDefault();
    if (editing.name.trim()) onSave();
  }

  function requestClose() {
    if (!dirty) {
      onCancel();
      return;
    }
    setDiscardOpen(true);
  }

  useEffect(() => {
    if (discardOpen) return; // the question on top closes itself with Escape
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.isComposing) return;
      if (keyIsForAnother(e, box.current, windowId)) return;
      e.preventDefault();
      e.stopPropagation();
      requestClose();
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [dirty, discardOpen, windowId]);

  return (
    <>
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-label={isNew ? "Add contact" : "Edit contact"}
        className={
          isMobile
            ? "fixed inset-0 z-[10001] flex items-end bg-shell-bg-deep/70"
            : "fixed inset-0 z-[10001] flex items-center justify-center bg-shell-bg-deep/70 p-4"
        }
        onClick={(e) => {
          if (e.target === e.currentTarget) requestClose();
        }}
      >
        <div
          className={
            isMobile
              ? "relative w-full max-h-[92%] overflow-y-auto rounded-t-3xl bg-shell-bg p-5 text-shell-text shadow-2xl ring-1 ring-shell-border-strong"
              : "relative w-full max-w-md max-h-full overflow-y-auto rounded-3xl bg-shell-bg p-5 text-shell-text shadow-2xl ring-1 ring-shell-border-strong"
          }
          onClick={(e) => e.stopPropagation()}
        >
          <h2 className="m-0 mb-4 text-[17px] font-bold pr-10">
            {isNew ? "New Contact" : "Edit Contact"}
          </h2>

          <form
            onSubmit={(e) => {
              e.preventDefault();
            }}
            className="flex flex-col gap-3"
          >
            <GroupCard label="Contact">
              <div className="flex w-full flex-col gap-1">
                <label htmlFor="contact-name" className="text-[13px] font-medium text-shell-text">Name</label>
                <input
                  id="contact-name"
                  value={editing.name}
                  onChange={(e) => onChange({ ...editing, name: e.target.value })}
                  placeholder="Full name"
                  aria-label="Name"
                  onKeyDown={saveOnEnter}
                  className="h-9 w-full rounded-xl bg-shell-surface-active px-3 text-sm text-shell-text outline-none placeholder:text-shell-text/70 focus-visible:ring-2 focus-visible:ring-accent max-md:h-11 max-md:text-base"
                />
              </div>
              <div className="flex w-full flex-col gap-1">
                <label htmlFor="contact-email" className="text-[13px] font-medium text-shell-text">Email</label>
                <input
                  id="contact-email"
                  value={editing.email}
                  onChange={(e) => onChange({ ...editing, email: e.target.value })}
                  placeholder="email@example.com"
                  aria-label="Email"
                  onKeyDown={saveOnEnter}
                  className="h-9 w-full rounded-xl bg-shell-surface-active px-3 text-sm text-shell-text outline-none placeholder:text-shell-text/70 focus-visible:ring-2 focus-visible:ring-accent max-md:h-11 max-md:text-base"
                />
              </div>
              <div className="flex w-full flex-col gap-1">
                <label htmlFor="contact-phone" className="text-[13px] font-medium text-shell-text">Phone</label>
                <input
                  id="contact-phone"
                  value={editing.phone}
                  onChange={(e) => onChange({ ...editing, phone: e.target.value })}
                  placeholder="+1 234 567 890"
                  aria-label="Phone"
                  onKeyDown={saveOnEnter}
                  className="h-9 w-full rounded-xl bg-shell-surface-active px-3 text-sm text-shell-text outline-none placeholder:text-shell-text/70 focus-visible:ring-2 focus-visible:ring-accent max-md:h-11 max-md:text-base"
                />
              </div>
              <div className="flex w-full flex-col gap-1">
                <label htmlFor="contact-notes" className="text-[13px] font-medium text-shell-text">Notes</label>
                <textarea
                  id="contact-notes"
                  value={editing.notes}
                  onChange={(e) => onChange({ ...editing, notes: e.target.value })}
                  placeholder="Notes…"
                  aria-label="Notes"
                  className="min-h-24 w-full resize-y rounded-xl bg-shell-surface-active px-3 py-2 text-sm text-shell-text outline-none placeholder:text-shell-text/70 focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11 max-md:text-base"
                />
              </div>
            </GroupCard>

            <div className="flex justify-end gap-2 pt-1">
              <PillButton type="button" onClick={requestClose}>
                Cancel
              </PillButton>
              <PillButton type="button" variant="primary" disabled={!editing.name.trim()} onClick={() => { if (editing.name.trim()) onSave(); }}>
                Save
              </PillButton>
            </div>
          </form>
          <button
            type="button"
            onClick={requestClose}
            aria-label="Close form"
            className="absolute right-3 top-3 inline-flex h-9 w-9 items-center justify-center rounded-full text-shell-text-secondary hover:bg-shell-surface-hover max-md:h-11 max-md:w-11"
          >
            <X size={16} />
          </button>
        </div>
      </div>

      {discardOpen && (
        <Dialog
          title="Discard changes?"
          onClose={() => setDiscardOpen(false)}
          actions={
            <>
              <PillButton onClick={() => setDiscardOpen(false)}>Keep editing</PillButton>
              <PillButton danger onClick={() => { setDiscardOpen(false); onCancel(); }}>Discard</PillButton>
            </>
          }
        >
          <p className="m-0 text-sm text-shell-text/70">Your typed text will be thrown away.</p>
        </Dialog>
      )}
    </>
  );
}
