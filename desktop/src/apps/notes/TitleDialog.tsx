import { useState } from "react";
import { Dialog, PillButton } from "@/components/look";
import { cn } from "@/lib/utils";
import { words } from "./api";
import { FIELD } from "./styles";

/** Asks for the title: of a new note, or a new one for a note. */
export function TitleDialog({ heading, start = "", action, onSave, onClose }: {
  heading: string;
  start?: string;
  action: string;
  onSave: (title: string) => Promise<void>;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(start);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function save() {
    if (!title.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onSave(title.trim());
    } catch (e) {
      setError(words(e));
      setBusy(false);
    }
  }
  return (
    <Dialog title={heading} onClose={onClose} busy={busy} actions={
      <>
        <PillButton onClick={onClose} disabled={busy}>Cancel</PillButton>
        <PillButton variant="primary" onClick={() => void save()} disabled={busy || !title.trim()}>{busy ? "Saving..." : action}</PillButton>
      </>
    }>
      <input autoFocus value={title} onChange={(e) => setTitle(e.target.value)} maxLength={255} placeholder="Title" aria-label="Note title"
        onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); void save(); } }} className={cn(FIELD, "h-9 max-md:h-11")} />
      {error && <p role="alert" className="m-0 text-sm text-shell-danger">{error}</p>}
    </Dialog>
  );
}
