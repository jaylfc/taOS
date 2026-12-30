import { useState } from "react";
import { History, Pencil, Trash2 } from "lucide-react";
import { PillButton, RoundButton, useMenu } from "@/components/look";
import type { MenuItem } from "@/components/ContextMenu";
import { copyText } from "@/lib/clipboard";
import { words } from "./api";
import { EntryHistory } from "./EntryHistory";
import { FIELD } from "./styles";
import { when, type NoteEntry } from "./types";

export function EntryRow({ entry, docId, canEdit, draft, onDraft, onClearDraftIf, onSave, onDelete }: {
  entry: NoteEntry;
  docId: string;
  canEdit: boolean;
  /** The text being changed; kept by the app, so that leaving the note does not lose it. */
  draft: string | undefined;
  onDraft: (text: string | undefined) => void;
  onClearDraftIf: (expected: string) => void;
  onSave: (text: string) => Promise<void>;
  onDelete: () => void;
}) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState(false);
  const editing = draft !== undefined;

  const items: MenuItem[] = [
    { label: "Copy text", action: () => void copyText(entry.text) },
    { label: history ? "Hide history" : "Show history", action: () => setHistory((v) => !v) },
  ];
  if (canEdit) items.push({ label: "Edit", action: () => onDraft(draft ?? entry.text) }, { label: "Delete entry", action: onDelete });
  const menu = useMenu(() => items);

  async function save() {
    const raw = draft;
    const text = raw?.trim();
    if (!raw || !text) return;
    if (text === entry.text) return onDraft(undefined);
    setSaving(true);
    setError(null);
    try {
      await onSave(text);
      onClearDraftIf(raw);
    } catch (e) {
      setError(words(e));
    }
    setSaving(false);
  }

  return (
    <li className="flex flex-col gap-2 rounded-[20px] bg-shell-surface p-4" {...menu.bind}>
      {editing ? (
        <>
          <textarea autoFocus value={draft} onChange={(e) => onDraft(e.target.value)} rows={4} maxLength={20000} disabled={saving} aria-label="Entry text"
            onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void save(); } }} className={`${FIELD} resize-y py-2.5`} />
          {error && <p role="alert" className="m-0 text-[13px] text-shell-danger">{error}</p>}
          <div className="flex justify-end gap-2">
            <PillButton onClick={() => { setError(null); onDraft(undefined); }} disabled={saving} accessibleName="Cancel edit">Cancel</PillButton>
            <PillButton variant="primary" onClick={() => void save()} disabled={saving || !draft.trim()} accessibleName="Save edit">{saving ? "Saving..." : "Save"}</PillButton>
          </div>
        </>
      ) : (
        <p className="m-0 whitespace-pre-wrap text-[15px] leading-6 text-shell-text [overflow-wrap:anywhere]">{entry.text}</p>
      )}
      <div className="flex items-center gap-1.5">
        <span className="min-w-0 flex-1 truncate text-[13px] text-shell-text/70">{[entry.author, when(entry.createdAt)].filter(Boolean).join(", ")}</span>
        <RoundButton icon={History} label="Entry history" aria-expanded={history} onClick={() => setHistory((v) => !v)} />
        {canEdit && !editing && <RoundButton icon={Pencil} label="Edit entry" onClick={() => onDraft(entry.text)} />}
        {canEdit && <RoundButton icon={Trash2} label="Delete entry" onClick={onDelete} />}
      </div>
      {history && <EntryHistory key={entry.text} docId={docId} entryId={entry.id} onClose={() => setHistory(false)} />}
      {menu.node}
    </li>
  );
}
