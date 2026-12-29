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
              className="rounded-full bg-accent/10 px-2 py-1 text-xs font-medium text-accent hover:bg-accent/20"
            >
              + New
            </button>
          </div>
          {loading && lists.length === 0 ? (
            <p className="text-xs text-shell-text-tertiary">Loading…</p>
          ) : lists.length === 0 ? (
            <p className="text-xs text-shell-text-secondary">No lists yet.</p>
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
                  className={`flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-sm cursor-pointer transition-colors ${lst.id === selectedListId ? "bg-shell-surface-active text-shell-text" : "text-shell-text-secondary hover:bg-shell-surface-hover hover:text-shell-text"}`}
                >
                  <span className="truncate">{lst.title || "Untitled list"}</span>
                  <button
                    type="button"
                    aria-label={`Delete ${lst.title || "Untitled list"}`}
                    onClick={(e) => { e.stopPropagation(); setDeleteConfirmId(lst.id); }}
                    className="rounded p-0.5 text-shell-text-tertiary hover:text-red-400"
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
            <p className="text-sm text-shell-text-secondary">Select or create a list.</p>
          ) : (
            <div className="flex flex-col gap-3 h-full">
              <header className="flex items-center gap-2">
                <h3 className="text-sm font-semibold text-shell-text truncate">{selectedList.title || "Untitled list"}</h3>
                {selectedList.description && (
                  <span className="text-xs text-shell-text-tertiary truncate" title={selectedList.description}>{selectedList.description}</span>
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
                  className="flex-1 rounded-lg border border-shell-border bg-shell-surface px-3 py-1.5 text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line disabled:opacity-50"
                />
                <button
                  type="submit"
                  disabled={submitting || !quickText.trim()}
                  aria-label="Add entry"
                  className="rounded-lg bg-accent/10 px-3 py-1.5 text-sm font-medium text-accent hover:bg-accent/20 disabled:opacity-50"
                >
                  {submitting ? "Adding…" : "Add"}
                </button>
              </form>

              {error && (
                <p role="alert" className="text-xs text-red-400">{error}</p>
              )}

              {loading ? (
                <p className="text-sm text-shell-text-tertiary">Loading entries…</p>
              ) : entries.length === 0 ? (
                <p className="text-sm text-shell-text-secondary">No entries yet. Type above and press Enter to add one.</p>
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
