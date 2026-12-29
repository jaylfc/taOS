import { type Project } from "@/lib/projects";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { CreateListDialog } from "./CreateListDialog";
import { ListEntryRow } from "./lists/ListEntryRow";
import { useLists } from "./lists/use-lists";
import styles from "./ProjectsApp.module.css";

export function ProjectLists({ project }: { project: Project }) {
  const {
    lists,
    selectedListId,
    setSelectedListId,
    entries,
    loading,
    error,
    quickText,
    setQuickText,
    submitting,
    createDialogOpen,
    setCreateDialogOpen,
    deleteConfirmId,
    setDeleteConfirmId,
    removeConfirmEntry,
    setRemoveConfirmEntry,
    showOriginalId,
    setShowOriginalId,
    quickInputRef,
    handleCreatedList,
    confirmDeleteList,
    confirmRemoveEntry,
    createEntry,
    toggleDone,
    updateEntryStatus,
    selectedList,
  } = useLists(project);

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className={`${styles.listsContainer} flex flex-1 min-h-0 gap-3`}>
        <aside className={styles.listsRail} aria-label="Lists">
          <div className="flex items-center justify-between mb-2">
            <h2 className="text-sm font-semibold text-shell-text">Lists</h2>
            <button
              type="button"
              onClick={() => setCreateDialogOpen(true)}
              aria-label="Create new list"
              className="min-h-8 rounded-full bg-shell-surface-active px-3 text-xs font-semibold max-md:min-h-11"
            >
              + New
            </button>
          </div>
          {loading && lists.length === 0 ? (
            <p className="text-xs text-shell-text/70">Loading…</p>
          ) : lists.length === 0 ? (
            <p className="text-xs text-shell-text/70">No lists yet.</p>
          ) : (
            <ul className="flex flex-col gap-1" role="listbox" aria-label="Project lists">
              {lists.map((lst) => (
                <li
                  key={lst.id}
                  role="option"
                  aria-selected={lst.id === selectedListId}
                  tabIndex={0}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSelectedListId(lst.id); } }}
                  onClick={() => setSelectedListId(lst.id)}
                  className={`flex items-center justify-between gap-2 rounded-[14px] min-h-11 px-3 py-2 text-sm font-semibold cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent transition-colors ${lst.id === selectedListId ? "bg-accent-soft text-shell-text" : "text-shell-text/70 hover:bg-shell-surface-hover hover:text-shell-text"}`}
                >
                  <span className="truncate">{lst.title || "Untitled list"}</span>
                  <button
                    type="button"
                    aria-label={`Delete ${lst.title || "Untitled list"}`}
                    onClick={(e) => { e.stopPropagation(); setDeleteConfirmId(lst.id); }}
                    className="rounded p-0.5 text-shell-text/70 hover:text-shell-danger"
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <main className={styles.listsEntriesPanel} aria-label="List entries">
          {!selectedListId ? (
            <p className="text-sm text-shell-text/70">Select or create a list.</p>
          ) : (
            <div className="flex flex-col gap-3 h-full">
              <header className="flex items-center gap-2">
                <h3 className="text-sm font-semibold text-shell-text truncate">{selectedList.title || "Untitled list"}</h3>
                {selectedList.description && (
                  <span className="text-xs text-shell-text/70 truncate" title={selectedList.description}>{selectedList.description}</span>
                )}
              </header>

              <form onSubmit={createEntry} className="flex gap-2">
                <label htmlFor={`quick-add-${selectedList.id}`} className="sr-only">Add entry to {selectedList.title || "Untitled list"}</label>
                <input
                  ref={quickInputRef}
                  id={`quick-add-${selectedList.id}`}
                  type="text"
                  value={quickText}
                  onChange={(e) => setQuickText(e.target.value)}
                  placeholder="Add entry…"
                  disabled={submitting}
                  aria-label={`Quick add entry to ${selectedList.title || "Untitled list"}`}
                  className="h-9 min-w-0 flex-1 rounded-full bg-shell-surface-active px-4 text-sm outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-45 max-md:h-11"
                />
                <button
                  type="submit"
                  disabled={submitting || !quickText.trim()}
                  aria-label="Add entry"
                  className="h-9 rounded-full bg-accent px-5 text-[13px] font-semibold text-on-accent disabled:opacity-45 max-md:h-11"
                >
                  {submitting ? "Adding…" : "Add"}
                </button>
              </form>

              {error && (
                <p role="alert" className="text-xs text-shell-danger">{error}</p>
              )}

              {loading ? (
                <p className="text-sm text-shell-text/70">Loading entries…</p>
              ) : entries.length === 0 ? (
                <p className="text-sm text-shell-text/70">No entries yet. Type above and press Enter to add one.</p>
              ) : (
                <ul className="flex flex-col gap-2" aria-label="Entries">
                  {entries.map((entry) => (
                    <ListEntryRow
                      key={entry.id}
                      entry={entry}
                      showOriginal={showOriginalId === entry.id}
                      onShowOriginal={() => setShowOriginalId(showOriginalId === entry.id ? null : entry.id)}
                      onToggleDone={() => toggleDone(entry)}
                      onStatus={(status) => updateEntryStatus(entry, status)}
                      onDelete={() => setRemoveConfirmEntry({ listId: entry.list_id, entryId: entry.id })}
                    />
                  ))}
                </ul>
              )}
            </div>
          )}
        </main>
      </div>

      {createDialogOpen && (
        <CreateListDialog
          projectId={project.id}
          onClose={() => setCreateDialogOpen(false)}
          onCreated={handleCreatedList}
        />
      )}

      <ConfirmDialog
        open={!!deleteConfirmId}
        title="Delete list"
        message="This will delete the list and all its entries. This cannot be undone."
        confirmLabel="Delete"
        cancelLabel="Cancel"
        danger
        onConfirm={confirmDeleteList}
        onCancel={() => setDeleteConfirmId(null)}
      />

      <ConfirmDialog
        open={!!removeConfirmEntry}
        title="Remove entry"
        message="Remove this entry from the list?"
        confirmLabel="Remove"
        cancelLabel="Cancel"
        danger
        onConfirm={confirmRemoveEntry}
        onCancel={() => setRemoveConfirmEntry(null)}
      />
    </div>
  );
}
