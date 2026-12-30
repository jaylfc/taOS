import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Plus, StickyNote } from "lucide-react";
import { PillButton, SideList, useCompact } from "@/components/look";
import { useOnBackendRecovered } from "@/hooks/use-on-backend-recovered";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { cn } from "@/lib/utils";
import { createNote, getNotes, words } from "./notes/api";
import { NotePage, type Drafts } from "./notes/NotePage";
import { TitleDialog } from "./notes/TitleDialog";
import { noteTitle, when, type NoteDoc } from "./notes/types";

export function NotesApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [notes, setNotes] = useState<NoteDoc[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [query, setQuery] = useState("");
  // what is written and not yet saved, of every note, as long as the app is open
  const [texts, setTexts] = useState<Record<string, string | undefined>>({});
  const drafts = useMemo<Drafts>(() => ({
    get: (key) => texts[key],
    set: (key, text) => setTexts((all) => ({ ...all, [key]: text })),
    clearIf: (key, expected) => setTexts((all) => (all[key] === expected ? { ...all, [key]: undefined } : all)),
  }), [texts]);

  const newest = useRef(0);
  const load = useCallback(async () => {
    const mine = ++newest.current;
    try {
      const fresh = await getNotes();
      if (newest.current === mine) { setNotes(fresh); setError(null); }
    } catch (e) {
      if (newest.current === mine) setError(words(e));
    }
  }, []);
  useEffect(() => {
    void load();
    return () => { newest.current += 1; };
  }, [load]);
  useRefreshOnFocus(load);
  useOnBackendRecovered(load);

  const find = query.trim().toLowerCase();
  const shown = notes?.filter((n) => noteTitle(n).toLowerCase().includes(find));

  const list = (
    <SideList title="Notes" actionIcon={Plus} actionLabel="New note" onAction={() => setCreating(true)}
      query={query} onQueryChange={setQuery} searchPlaceholder="Search" className={compact ? "w-full" : undefined}>
      {error && (
        <div className="flex flex-col items-start gap-2 px-2.5 pb-2">
          <p role="alert" className="m-0 text-sm text-shell-danger">{error}</p>
          <PillButton onClick={() => { setError(null); void load(); }}>Try again</PillButton>
        </div>
      )}
      {!notes && !error && <p className="m-0 px-2.5 text-sm text-shell-text/70">Loading...</p>}
      {notes?.length === 0 && (
        <div className="flex flex-col items-start gap-3 px-2.5">
          <p className="m-0 text-sm text-shell-text/70">No notes yet. Write one for yourself, or share it with people and agents.</p>
          <PillButton variant="primary" onClick={() => setCreating(true)}>Write a note</PillButton>
        </div>
      )}
      {!!notes?.length && shown?.length === 0 && <p className="m-0 px-2.5 text-sm text-shell-text/70">No note has this title.</p>}
      {!!shown?.length && (
        <ul aria-label="Notes" className="m-0 flex list-none flex-col gap-0.5 p-0">
          {shown.map((n) => (
            <li key={n.id}>
              <button type="button" aria-label={`${noteTitle(n)}, ${when(n.updatedAt)}`} aria-current={selected === n.id ? "page" : undefined} onClick={() => setSelected(n.id)}
                className={cn("flex min-h-[52px] w-full flex-col justify-center gap-0.5 rounded-xl px-2.5 py-2 text-left text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent",
                  selected === n.id ? "bg-accent-soft" : "hover:bg-shell-surface-hover")}>
                <span className="w-full truncate text-sm font-semibold">{noteTitle(n)}</span>
                <span className="text-[13px] text-shell-text/70">{when(n.updatedAt)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </SideList>
  );
  const page = selected
    ? <NotePage key={selected} docId={selected} drafts={drafts} onBack={compact ? () => setSelected(null) : undefined} onChanged={() => void load()} />
    : (
      <div className="flex h-full flex-col items-center justify-center gap-2 p-8 text-center text-sm text-shell-text/70">
        <StickyNote size={32} aria-hidden="true" />
        <p className="m-0">Choose a note, or write a new one.</p>
      </div>
    );

  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {(!compact || !selected) && list}
      {(!compact || selected) && <main className="min-h-0 min-w-0 flex-1">{page}</main>}
      {creating && (
        <TitleDialog heading="New note" action="Create" onClose={() => setCreating(false)}
          onSave={async (title) => { const n = await createNote(title); setCreating(false); setSelected(n.id); void load(); }} />
      )}
    </div>
  );
}
