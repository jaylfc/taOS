import { useState, type FormEvent } from "react";
import { Dialog, PillButton } from "@/components/look";

/** Asks for the name of a new folder, or for a new name. It stays open with
 *  the reason when the controller refuses. */
export function NameDialog({ title, action, initial = "", onSubmit, onClose }: {
  title: string;
  action: string;
  initial?: string;
  /** null when it worked, else the reason. */
  onSubmit: (name: string) => Promise<string | null>;
  onClose: () => void;
}) {
  const [name, setName] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const clean = name.trim();

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy || !clean) return;
    if (clean === initial) { onClose(); return; }
    if (clean.includes("/") || clean === "." || clean === "..") {
      setProblem("A name cannot contain “/” and cannot be only dots.");
      return;
    }
    setBusy(true);
    const reason = await onSubmit(clean);
    if (reason === null) { onClose(); return; }
    setBusy(false);
    setProblem(reason);
  };

  return (
    <Dialog title={title} onClose={onClose} busy={busy}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <input
          autoFocus
          value={name}
          onChange={(e) => { setName(e.target.value); setProblem(null); }}
          onFocus={(e) => {
            // the ending stays: only the name before it is selected
            const dot = e.target.value.lastIndexOf(".");
            e.target.setSelectionRange(0, dot > 0 ? dot : e.target.value.length);
          }}
          aria-label="Name"
          aria-invalid={problem !== null}
          autoComplete="off"
          spellCheck={false}
          className="h-10 w-full rounded-xl bg-shell-surface px-3 text-sm text-shell-text outline-none ring-1 ring-shell-border-strong focus:ring-2 focus:ring-accent max-md:h-11 max-md:text-base"
        />
        {problem && <p role="alert" className="m-0 text-sm text-shell-danger">{problem}</p>}
        <div className="flex justify-end gap-2">
          <PillButton onClick={onClose} disabled={busy}>Cancel</PillButton>
          <PillButton type="submit" variant="primary" disabled={busy || !clean}>{action}</PillButton>
        </div>
      </form>
    </Dialog>
  );
}
