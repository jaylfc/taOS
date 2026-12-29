import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useFocusTrap } from "@/hooks/use-focus-trap";

export interface TaskCreatePayload {
  title: string;
}

interface Props {
  open: boolean;
  onClose: () => void;
  onSubmit: (payload: TaskCreatePayload) => Promise<void>;
}

export function TaskCreateSheet({ open, onClose, onSubmit }: Props) {
  const [title, setTitle] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setTitle("");
      setError(null);
      const t = setTimeout(() => inputRef.current?.focus(), 50);
      return () => clearTimeout(t);
    }
  }, [open]);

  // Tab stays in the sheet, and the focus goes back to what opened it
  const form = useRef<HTMLFormElement>(null);
  useFocusTrap(form, open);
  // controls turned off while the card is made would leave the focus outside
  useEffect(() => {
    if (submitting) form.current?.focus();
  }, [submitting]);

  // Escape closes, except while the card is being made: a refusal must be seen
  const now = useRef({ submitting, onClose });
  now.current = { submitting, onClose };
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.isComposing && !now.current.submitting) now.current.onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  if (!open) return null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      await onSubmit({ title: title.trim() });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create task");
    } finally {
      setSubmitting(false);
    }
  };

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label="New card"
      data-testid="task-create-sheet"
      className="fixed inset-0 z-50 flex items-end justify-center md:items-center md:p-4"
    >
      <button
        type="button"
        aria-label="Dismiss"
        className="absolute inset-0 bg-shell-bg-deep/70 disabled:cursor-not-allowed"
        onClick={onClose}
        disabled={submitting}
      />
      <form
        ref={form}
        tabIndex={-1}
        onSubmit={submit}
        className="relative z-10 outline-none w-full rounded-t-3xl bg-shell-bg p-5 text-shell-text shadow-2xl ring-1 ring-shell-border-strong md:max-w-md md:rounded-3xl"
        style={{ paddingBottom: "calc(env(safe-area-inset-bottom, 0px) + 1rem)" }}
      >
        <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-shell-border-strong md:hidden" />
        <h2 className="mb-3 text-base font-semibold">New card</h2>
        <input
          ref={inputRef}
          type="text"
          aria-label="Task title"
          placeholder="Task title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          className="w-full rounded-full bg-shell-surface-active px-4 py-3 text-base outline-none focus:ring-2 focus:ring-accent"
          disabled={submitting}
        />
        {error && (
          <div role="alert" className="mt-2 text-sm text-shell-danger">
            {error}
          </div>
        )}
        <div className="mt-3 flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="min-h-11 rounded-full bg-shell-surface-active px-5 text-sm font-semibold disabled:opacity-45"
            disabled={submitting}
          >
            Cancel
          </button>
          <button
            type="submit"
            className="min-h-11 rounded-full bg-accent px-5 text-sm font-semibold text-on-accent disabled:opacity-45"
            disabled={!title.trim() || submitting}
          >
            {submitting ? "Creating…" : "Create"}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
