import { ListChecks, AlertCircle, ChevronLeft } from "lucide-react";
import { PillButton, GroupCard, Dialog } from "@/components/look";
import { TodoItemRow, type TodoItem } from "./TodoItemRow";
import { TodoAddTaskForm } from "./TodoAddTaskForm";
import { useTodoDetail } from "./useTodoDetail";

export function TodoDetailPane({
  listId,
  onBack,
}: {
  listId: string;
  onBack: () => void;
}) {
  const {
    doc, loading, error, newText, setNewText, newDueAt, setNewDueAt,
    newRemindAt, setNewRemindAt, adding, pendingDelete, setPendingDelete,
    addItem, deleteItem, editItem, toggleDone, moveItem, loadDoc,
  } = useTodoDetail(listId);

  // On the phone this is the only way back, so it is there in every state.
  const back = (
    <button
      type="button"
      onClick={onBack}
      aria-label="Back to lists"
      className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-shell-text/70 transition-colors hover:text-shell-text md:hidden"
    >
      <ChevronLeft size={20} />
    </button>
  );

  if (loading) {
    return (
      <div className="flex h-full flex-col px-4 py-3">
        {back}
        <div className="flex flex-1 items-center justify-center">
          <p className="text-sm text-shell-text/70">Loading...</p>
        </div>
      </div>
    );
  }

  if (!doc) {
    return (
      <div className="flex h-full flex-col px-4 py-3">
        {back}
        <div className="flex flex-1 flex-col items-center justify-center gap-3">
          <p className="text-sm text-shell-danger" role="alert">
            {error ?? "List not found."}
          </p>
          <PillButton onClick={() => void loadDoc()}>Try again</PillButton>
        </div>
      </div>
    );
  }

  const items: TodoItem[] = Array.isArray(doc.items) ? doc.items : [];
  const incomplete = items.filter((i) => !i.done);
  const complete = items.filter((i) => i.done);

  const pendingItem = pendingDelete
    ? items.find((i) => i.id === pendingDelete)
    : null;

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <div className="flex items-center gap-2 px-4 py-3">
        {back}
        <h2 className="flex-1 truncate text-sm font-semibold text-shell-text">
          {doc.title}
        </h2>
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-4">
        <div className="mx-auto flex w-full max-w-[960px] flex-col gap-4">
          {error && (
            <div
              className="flex items-center gap-2 rounded-[20px] bg-shell-danger/10 px-3 py-2 text-xs text-shell-danger"
              role="alert"
            >
              <AlertCircle size={13} className="shrink-0" />
              {error}
            </div>
          )}

          <TodoAddTaskForm
            newText={newText}
            setNewText={setNewText}
            newDueAt={newDueAt}
            setNewDueAt={setNewDueAt}
            newRemindAt={newRemindAt}
            setNewRemindAt={setNewRemindAt}
            adding={adding}
            onAdd={addItem}
          />

          {incomplete.length > 0 && (
            <GroupCard label="Incomplete tasks">
              {incomplete.map((item) => (
                <TodoItemRow
                  key={item.id}
                  item={item}
                  sectionItems={incomplete}
                  onToggleDone={toggleDone}
                  onEditSave={editItem}
                  onDelete={setPendingDelete}
                  onMove={(id, dir) => moveItem(id, dir, incomplete)}
                />
              ))}
            </GroupCard>
          )}

          {complete.length > 0 && (
            <div className="flex flex-col gap-2">
              <p className="px-1 text-xs font-medium text-shell-text/70">
                Completed ({complete.length})
              </p>
              <GroupCard label="Completed tasks">
                {complete.map((item) => (
                  <TodoItemRow
                    key={item.id}
                    item={item}
                    sectionItems={complete}
                    onToggleDone={toggleDone}
                    onEditSave={editItem}
                    onDelete={setPendingDelete}
                    onMove={(id, dir) => moveItem(id, dir, complete)}
                  />
                ))}
              </GroupCard>
            </div>
          )}

          {items.length === 0 && (
            <div className="flex flex-col items-center gap-2 py-10 text-center">
              <ListChecks size={28} className="text-shell-text/70" />
              <p className="text-sm text-shell-text/70">
                Nothing here yet. Add your first task above.
              </p>
            </div>
          )}
        </div>
      </div>

      {pendingDelete && (
        <Dialog
          title={`Delete "${pendingItem?.text ?? "task"}"?`}
          onClose={() => setPendingDelete(null)}
          actions={
            <>
              <PillButton onClick={() => setPendingDelete(null)}>Cancel</PillButton>
              <PillButton
                danger
                onClick={() => {
                  const id = pendingDelete;
                  setPendingDelete(null);
                  if (id) void deleteItem(id);
                }}
              >
                Delete
              </PillButton>
            </>
          }
        >
          <p className="text-sm text-shell-text/70">This cannot be undone.</p>
        </Dialog>
      )}
    </div>
  );
}
