import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeft, FilePlus, FileText, Menu, Trash2 } from "lucide-react";
import { useDropTarget } from "@/shell/dnd/use-drop-target";
import { randomId } from "@/lib/uid";
import { Dialog, PillButton, RoundButton, SideList, useCompact, useMenu } from "@/components/look";
import { cn } from "@/lib/utils";
import { MarkdownEditor, type MarkdownEditorHandle } from "./TextEditorApp/MarkdownEditor";
import {
  loadNotes,
  notePreview,
  noteTitle,
  saveNotesToStorage,
  saveToUserMemory,
  wordCount,
  type Note,
} from "./TextEditorApp/notes";

const QUIET = "text-shell-text/70";

type LoadState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "error" };

function NoteRow({
  note,
  active,
  onOpen,
  onDelete,
}: {
  note: Note;
  active: boolean;
  onOpen: () => void;
  onDelete: () => void;
}) {
  const title = noteTitle(note.content);
  const menu = useMenu(() => [
    { label: "Open", action: onOpen },
    { label: "Delete", action: onDelete, danger: true },
  ]);
  return (
    <li className="group relative" {...menu.bind}>
      <button
        type="button"
        aria-label={`Open ${title}`}
        aria-current={active ? "true" : undefined}
        onClick={onOpen}
        className={cn(
          "flex w-full min-w-0 flex-col items-start gap-0.5 rounded-[14px] px-2.5 py-2.5 text-left max-md:py-3",
          "outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent",
          active ? "bg-accent-soft" : "hover:bg-shell-surface-hover",
        )}
      >
        <span className="min-w-0 w-full truncate pr-12 text-sm font-semibold">{title}</span>
        {notePreview(note.content) && (
          <span className={cn("min-w-0 w-full truncate pr-12 text-[13px]", QUIET)}>{notePreview(note.content)}</span>
        )}
        <span className={cn("text-[11px]", QUIET)}>{new Date(note.updatedAt).toLocaleDateString()}</span>
      </button>
      <RoundButton
        icon={Trash2}
        label={`Delete ${title}`}
        onClick={(e) => {
          e.stopPropagation();
          onDelete();
        }}
        className="absolute right-1.5 top-2 size-9 opacity-0 focus-visible:opacity-100 group-hover:opacity-100 group-focus-within:opacity-100 max-md:opacity-100"
      />
      {menu.node}
    </li>
  );
}

export function TextEditorApp({ windowId: _windowId, url }: { windowId: string; url?: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [notes, setNotes] = useState<Note[]>(loadNotes);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [loadState, setLoadState] = useState<LoadState>({ kind: "idle" });
  const [saveError, setSaveError] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<Note | null>(null);
  const [urlNonce, setUrlNonce] = useState(0);
  const editorRef = useRef<MarkdownEditorHandle>(null);

  const activeNote = notes.find((n) => n.id === activeId) ?? null;

  useEffect(() => {
    const ok = saveNotesToStorage(notes);
    setSaveError(!ok);
  }, [notes]);

  useEffect(() => {
    if (!activeNote) return;
    const timer = setTimeout(() => saveToUserMemory(activeNote), 2000);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeNote?.content, activeNote?.id]);

  useEffect(() => {
    if (!url) return;
    let cancelled = false;
    setLoadState({ kind: "loading" });
    fetch(url)
      .then((r) => (r.ok ? r.text() : Promise.reject(r.status)))
      .then((text) => {
        if (cancelled) return;
        const note: Note = { id: randomId("file-"), content: text, updatedAt: Date.now() };
        setNotes((prev) => [note, ...prev]);
        setActiveId(note.id);
        setLoadState({ kind: "idle" });
      })
      .catch(() => {
        if (!cancelled) setLoadState({ kind: "error" });
      });
    return () => {
      cancelled = true;
    };
  }, [url, urlNonce]);

  const createNote = useCallback(() => {
    const note: Note = { id: randomId("note-"), content: "# New Text\n\nStart writing...", updatedAt: Date.now() };
    setNotes((prev) => [note, ...prev]);
    setActiveId(note.id);
  }, []);

  const confirmDelete = useCallback((note: Note) => {
    setPendingDelete(note);
  }, []);

  const doDelete = useCallback(() => {
    if (!pendingDelete) return;
    const id = pendingDelete.id;
    setNotes((prev) => prev.filter((n) => n.id !== id));
    setActiveId((cur) => (cur === id ? null : cur));
    setPendingDelete(null);
  }, [pendingDelete]);

  const handleChange = useCallback(
    (value: string) => {
      if (!activeId) return;
      setNotes((prev) => prev.map((n) => (n.id === activeId ? { ...n, content: value, updatedAt: Date.now() } : n)));
    },
    [activeId],
  );

  const { dropHandlers, isOver, isValidTarget } = useDropTarget({
    accept: ["message", "knowledge"],
    disabled: !activeNote,
    onDrop(payload) {
      let text = "";
      if (payload.kind === "message") {
        const deepLink = `${window.location.origin}/chat/${payload.channel_id}?msg=${payload.message_id}`;
        text = `> **@${payload.author_id}**: ${payload.excerpt}\n>\n> [Open in chat](${deepLink})\n`;
      } else if (payload.kind === "knowledge") {
        text = payload.url ? `[${payload.title}](${payload.url})` : payload.title;
      }
      if (text) editorRef.current?.insertAtCursor(text);
    },
  });

  const q = query.trim().toLowerCase();
  const sorted = [...notes].sort((a, b) => b.updatedAt - a.updatedAt);
  const shown = q
    ? sorted.filter((n) => `${noteTitle(n.content)} ${n.content}`.toLowerCase().includes(q))
    : sorted;

  const side = (
    <SideList
      title="Text Editor"
      actionIcon={FilePlus}
      actionLabel="New text"
      onAction={createNote}
      query={query}
      onQueryChange={setQuery}
      searchLabel="Search texts"
      searchPlaceholder="Search"
    >
      {notes.length === 0 ? (
        <div className="flex flex-col items-start gap-2 px-2.5 py-3">
          <p className="m-0 text-sm font-semibold">No texts yet</p>
          <p className={cn("m-0 text-[13px]", QUIET)}>Create a text to start writing.</p>
          <PillButton variant="primary" onClick={createNote}>Create your first text</PillButton>
        </div>
      ) : shown.length === 0 ? (
        <p className={cn("m-0 px-2.5 py-3 text-[13px]", QUIET)}>No text matches.</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-0.5 p-0" aria-label="Texts">
          {shown.map((note) => (
            <NoteRow
              key={note.id}
              note={note}
              active={note.id === activeId}
              onOpen={() => setActiveId(note.id)}
              onDelete={() => confirmDelete(note)}
            />
          ))}
        </ul>
      )}
    </SideList>
  );

  const editorPane = (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="flex min-h-11 items-center gap-2 border-b border-shell-border px-2 py-1.5">
        {compact && activeNote ? (
          <RoundButton icon={ChevronLeft} label="Back to texts" onClick={() => setActiveId(null)} />
        ) : (
          <RoundButton
            icon={Menu}
            label={sidebarOpen ? "Hide texts list" : "Show texts list"}
            onClick={() => setSidebarOpen((v) => !v)}
          />
        )}
        {activeNote && <span className="min-w-0 flex-1 truncate text-sm font-medium">{noteTitle(activeNote.content)}</span>}
        {!activeNote && <span className="flex-1" />}
        {activeNote && (
          <span className={cn("shrink-0 text-[12px] tabular-nums", QUIET)}>{wordCount(activeNote.content)} words</span>
        )}
      </div>

      {loadState.kind === "error" && (
        <div role="alert" className="flex flex-wrap items-center gap-3 border-b border-shell-border px-3 py-2 text-sm text-shell-danger">
          <span>Could not load the file.</span>
          <PillButton onClick={() => setUrlNonce((n) => n + 1)}>Try again</PillButton>
        </div>
      )}
      {loadState.kind === "loading" && (
        <p className={cn("m-0 border-b border-shell-border px-3 py-2 text-sm", QUIET)} aria-live="polite">Loading file...</p>
      )}
      {saveError && (
        <p role="status" className={cn("m-0 border-b border-shell-border px-3 py-2 text-sm text-shell-danger")}>The text could not be saved.</p>
      )}

      <div
        className={cn("min-h-0 flex-1 overflow-hidden bg-shell-bg", isOver && isValidTarget && "ring-2 ring-inset ring-accent/50")}
        {...dropHandlers}
      >
        {activeNote ? (
          <MarkdownEditor key={activeNote.id} ref={editorRef} content={activeNote.content} onChange={handleChange} />
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
            <FileText aria-hidden="true" size={44} className={QUIET} />
            <p className={cn("m-0 text-sm", QUIET)}>Select a text or create a new one.</p>
            <PillButton variant="primary" onClick={createNote}>New text</PillButton>
          </div>
        )}
      </div>
    </div>
  );

  const deleteDialog = pendingDelete && (
    <Dialog
      title="Delete text"
      onClose={() => setPendingDelete(null)}
      actions={
        <>
          <PillButton onClick={() => setPendingDelete(null)}>Cancel</PillButton>
          <PillButton danger onClick={doDelete}>Delete</PillButton>
        </>
      }
    >
      <p className={cn("m-0 text-sm", QUIET)}>
        Delete “{noteTitle(pendingDelete.content)}”? This cannot be undone.
      </p>
    </Dialog>
  );

  if (compact) {
    return (
      <div ref={root} className="flex h-full min-h-0 flex-col overflow-hidden bg-shell-bg text-shell-text">
        {activeNote ? (
          editorPane
        ) : (
          <>
            <div className="min-h-0 flex-1 overflow-hidden">{side}</div>
            {loadState.kind === "error" && (
              <div role="alert" className="flex flex-wrap items-center gap-3 border-b border-shell-border px-3 py-2 text-sm text-shell-danger">
                <span>Could not load the file.</span>
                <PillButton onClick={() => setUrlNonce((n) => n + 1)}>Try again</PillButton>
              </div>
            )}
            {loadState.kind === "loading" && (
              <p className={cn("m-0 border-b border-shell-border px-3 py-2 text-sm", QUIET)} aria-live="polite">Loading file...</p>
            )}
            {saveError && (
              <p role="status" className={cn("m-0 border-b border-shell-border px-3 py-2 text-sm text-shell-danger")}>The text could not be saved.</p>
            )}
          </>
        )}
        {deleteDialog}
      </div>
    );
  }

  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {sidebarOpen && side}
      {editorPane}
      {deleteDialog}
    </div>
  );
}
