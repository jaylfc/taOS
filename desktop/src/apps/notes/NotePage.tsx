import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeft, Pencil } from "lucide-react";
import { Dialog, PillButton, PillTabs, RoundButton } from "@/components/look";
import { useOnBackendRecovered } from "@/hooks/use-on-backend-recovered";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { addEntry, deleteEntry, editEntry, getNote, renameNote, words } from "./api";
import { EntryRow } from "./EntryRow";
import { ShareTab } from "./ShareTab";
import { FIELD } from "./styles";
import { TitleDialog } from "./TitleDialog";
import { noteTitle, when, type NoteDetail, type NoteEntry } from "./types";

export interface Drafts {
  get: (key: string) => string | undefined;
  set: (key: string, text: string | undefined) => void;
  clearIf: (key: string, expected: string) => void;
}

export function NotePage({ docId, drafts, onBack, onChanged }: {
  docId: string;
  drafts: Drafts;
  /** Given when the page stands alone, on a phone. */
  onBack?: () => void;
  /** Something the list shows has changed. */
  onChanged: () => void;
}) {
  const [doc, setDoc] = useState<NoteDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState("entries");
  const [adding, setAdding] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [leaving, setLeaving] = useState<NoteEntry | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const newest = useRef(0);
  const load = useCallback(async () => {
    const mine = ++newest.current;
    try {
      const fresh = await getNote(docId);
      if (newest.current === mine) { setDoc(fresh); setError(null); }
    } catch (e) {
      if (newest.current === mine) setError(words(e));
    }
  }, [docId]);
  useEffect(() => {
    void load();
    return () => { newest.current += 1; };
  }, [load]);
  // agents write here too
  useRefreshOnFocus(load);
  useOnBackendRecovered(load);
  const changed = () => { onChanged(); return load(); };

  const key = `new:${docId}`;
  const draft = drafts.get(key) ?? "";
  async function add() {
    const raw = draft;
    const text = raw.trim();
    if (!text || adding) return;
    setAdding(true);
    setError(null);
    try {
      await addEntry(docId, text);
      drafts.clearIf(key, raw);
      await changed();
    } catch (e) {
      setError(words(e));
    }
    setAdding(false);
  }

  async function remove(entry: NoteEntry) {
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteEntry(docId, entry.id);
      drafts.set(`edit:${entry.id}`, undefined);
      setLeaving(null);
      void changed();
    } catch (e) {
      setDeleteError(words(e));
    }
    setDeleting(false);
  }

  const back = onBack && <RoundButton icon={ChevronLeft} label="Back to notes" onClick={onBack} />;
  if (!doc) {
    return (
      <div className="flex h-full flex-col p-3">
        <div className="flex">{back}</div>
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
          {error ? (
            <>
              <p role="alert" className="m-0 text-sm text-shell-danger">{error}</p>
              <PillButton onClick={() => { setError(null); void load(); }}>Try again</PillButton>
            </>
          ) : <p className="m-0 text-sm text-shell-text/70">Loading note...</p>}
        </div>
      </div>
    );
  }

  const canEdit = doc.access === "owner" || doc.access === "editor";
  const canAdd = doc.access !== "viewer";
  const shared = doc.members.length;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex shrink-0 flex-col gap-3 px-4 pb-3 pt-3">
        <div className="flex items-center gap-2.5">
          {back}
          <div className="min-w-0 flex-1">
            <h2 className="m-0 truncate text-[17px] font-bold text-shell-text" title={noteTitle(doc)}>{noteTitle(doc)}</h2>
            <p className="m-0 text-[13px] text-shell-text/70">Changed {when(doc.updatedAt)}</p>
          </div>
          {doc.access === "owner" && <RoundButton icon={Pencil} label="Rename note" onClick={() => setRenaming(true)} />}
        </div>
        <PillTabs label="Note" active={tab} onSelect={setTab}
          tabs={[{ id: "entries", label: "Entries" }, { id: "share", label: shared ? `Shared with ${shared}` : "Sharing" }]} />
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-6">
        <div className="mx-auto flex w-full max-w-[760px] flex-col gap-3">
          {error && (
            <div className="flex flex-wrap items-center gap-3">
              <p role="alert" className="m-0 min-w-0 flex-1 text-sm text-shell-danger">{error}</p>
              <PillButton onClick={() => void load()}>Load again</PillButton>
            </div>
          )}
          {tab === "share" ? <ShareTab doc={doc} onChanged={() => void load()} /> : (
            <>
              {canAdd ? (
                <div className="flex flex-col gap-2 rounded-[20px] bg-shell-surface p-4">
                  <textarea value={draft} onChange={(e) => drafts.set(key, e.target.value)} rows={3} maxLength={20000} disabled={adding}
                    placeholder="Write something..." aria-label="New entry"
                    onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void add(); } }} className={`${FIELD} resize-y py-2.5`} />
                  <div className="flex items-center justify-end gap-3">
                    <span className="min-w-0 flex-1 text-[13px] text-shell-text/70 max-md:hidden">Ctrl+Enter adds it too</span>
                    <PillButton variant="primary" onClick={() => void add()} disabled={adding || !draft.trim()} accessibleName="Add entry">{adding ? "Adding..." : "Add"}</PillButton>
                  </div>
                </div>
              ) : <p className="m-0 text-sm text-shell-text/70">You can read this note, but not write in it.</p>}
              {doc.entries.length === 0
                ? <p className="m-0 py-8 text-center text-sm text-shell-text/70">Nothing is written here yet.</p>
                : (
                  <ul aria-label="Entries" className="m-0 flex list-none flex-col gap-2.5 p-0">
                    {doc.entries.map((e) => (
                      <EntryRow key={e.id} entry={e} docId={doc.id} canEdit={canEdit}
                        draft={canEdit ? drafts.get(`edit:${e.id}`) : undefined} onDraft={(t) => drafts.set(`edit:${e.id}`, t)}
                        onClearDraftIf={(raw) => drafts.clearIf(`edit:${e.id}`, raw)}
                        onSave={async (t) => { await editEntry(doc.id, e.id, t); await load(); }}
                        onDelete={() => { setDeleteError(null); setLeaving(e); }} />
                    ))}
                  </ul>
                )}
            </>
          )}
        </div>
      </div>
      {renaming && (
        <TitleDialog heading="Rename note" start={doc.title} action="Rename" onClose={() => setRenaming(false)}
          onSave={async (title) => { await renameNote(doc.id, title); setRenaming(false); void changed(); }} />
      )}
      {leaving && (
        <Dialog title="Delete this entry?" onClose={() => setLeaving(null)} busy={deleting} actions={
          <>
            <PillButton onClick={() => setLeaving(null)} disabled={deleting}>Cancel</PillButton>
            <PillButton variant="primary" onClick={() => void remove(leaving)} disabled={deleting}>{deleting ? "Deleting..." : "Delete"}</PillButton>
          </>
        }>
          <p className="m-0 line-clamp-4 whitespace-pre-wrap rounded-xl bg-shell-surface px-3 py-2.5 text-sm text-shell-text [overflow-wrap:anywhere]">{leaving.text}</p>
          <p className="m-0 text-sm text-shell-text/80">The entry goes from the note and cannot be brought back. Its earlier versions stay stored.</p>
          {deleteError && <p role="alert" className="m-0 text-sm text-shell-danger">{deleteError}</p>}
        </Dialog>
      )}
    </div>
  );
}
