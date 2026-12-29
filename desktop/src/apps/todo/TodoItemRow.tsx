import { useState } from "react";
import {
  Bell,
  Clock,
  Square,
  CheckSquare,
  Pencil,
  Trash2,
  Check,
  X,
  ChevronUp,
  ChevronDown,
} from "lucide-react";
import { Button } from "@/components/ui";
import {
  formatDueDate,
  isOverdue,
  localInputToIsoOffset,
  relativeTime,
  timestampToLocalInput,
} from "./dateUtils";

export interface TodoItem {
  id: string;
  list_id: string;
  text: string;
  done: boolean;
  position: number;
  due_at: number | null;
  remind_at: number | null;
  author: string;
  created_at: number;
  updated_at: number;
}

export interface TodoItemPatch {
  text?: string;
  due_at?: string;
  remind_at?: string;
}

export function TodoItemRow({
  item,
  sectionItems,
  onToggleDone,
  onEditSave,
  onDelete,
  onMove,
}: {
  item: TodoItem;
  sectionItems: TodoItem[];
  onToggleDone: (id: string, done: boolean) => void;
  onEditSave: (id: string, patch: TodoItemPatch) => Promise<void>;
  onDelete: (id: string) => void;
  onMove: (id: string, direction: -1 | 1) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(item.text);
  const [baseDue, setBaseDue] = useState(() => timestampToLocalInput(item.due_at));
  const [baseRemind, setBaseRemind] = useState(() => timestampToLocalInput(item.remind_at));
  const [dueDraft, setDueDraft] = useState(baseDue);
  const [remindDraft, setRemindDraft] = useState(baseRemind);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  function openEdit() {
    const due = timestampToLocalInput(item.due_at);
    const rem = timestampToLocalInput(item.remind_at);
    setDraft(item.text);
    setBaseDue(due);
    setBaseRemind(rem);
    setDueDraft(due);
    setRemindDraft(rem);
    setSaveError(null);
    setEditing(true);
  }

  async function save() {
    const trimmed = draft.trim();
    if (!trimmed) {
      setEditing(false);
      return;
    }

    const patch: TodoItemPatch = {};
    if (trimmed !== item.text) {
      patch.text = trimmed;
    }
    if (dueDraft !== baseDue) {
      if (dueDraft === "") {
        patch.due_at = "";
      } else {
        const iso = localInputToIsoOffset(dueDraft);
        if (!iso) {
          setSaveError("Invalid due date (that clock time does not exist on that day).");
          return;
        }
        patch.due_at = iso;
      }
    }
    if (remindDraft !== baseRemind) {
      if (remindDraft === "") {
        patch.remind_at = "";
      } else {
        const iso = localInputToIsoOffset(remindDraft);
        if (!iso) {
          setSaveError("Invalid reminder time (that clock time does not exist on that day).");
          return;
        }
        patch.remind_at = iso;
      }
    }

    if (Object.keys(patch).length === 0) {
      setEditing(false);
      return;
    }

    setSaving(true);
    setSaveError(null);
    try {
      await onEditSave(item.id, patch);
      setEditing(false);
    } catch (e) {
      setSaveError(
        e instanceof Error ? e.message : "Could not save the edit.",
      );
    } finally {
      setSaving(false);
    }
  }

  const overdue = item.due_at && isOverdue(item.due_at) && !item.done;
  const sectionIdx = sectionItems.findIndex((i) => i.id === item.id);

  return (
    <li className="group flex flex-col gap-1">
      <div
        className={[
          "flex items-start gap-2 rounded-lg border px-3 py-2.5",
          overdue
            ? "border-red-500/30 bg-red-500/5"
            : "border-shell-border bg-shell-surface",
        ].join(" ")}
      >
        {editing ? (
          <div className="flex flex-1 flex-col gap-2">
            <textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              rows={2}
              maxLength={20000}
              aria-label="Edit task text"
              autoFocus
              disabled={saving}
              className="resize-none rounded-lg border border-shell-border bg-shell-bg-deep px-3 py-2 text-sm text-shell-text placeholder:text-shell-text-tertiary focus:outline-none focus:ring-2 focus:ring-accent/40"
            />
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <label className="flex flex-col gap-1 text-xs text-shell-text-secondary">
                <span>Due</span>
                <input
                  type="datetime-local"
                  value={dueDraft}
                  onChange={(e) => setDueDraft(e.target.value)}
                  aria-label="Edit task due date"
                  disabled={saving}
                  className="w-full rounded-lg border border-shell-border bg-shell-bg-deep px-2.5 py-1.5 text-xs text-shell-text focus:outline-none focus:ring-2 focus:ring-accent/40"
                />
              </label>
              <label className="flex flex-col gap-1 text-xs text-shell-text-secondary">
                <span>Remind</span>
                <input
                  type="datetime-local"
                  value={remindDraft}
                  onChange={(e) => setRemindDraft(e.target.value)}
                  aria-label="Edit task reminder"
                  disabled={saving}
                  className="w-full rounded-lg border border-shell-border bg-shell-bg-deep px-2.5 py-1.5 text-xs text-shell-text focus:outline-none focus:ring-2 focus:ring-accent/40"
                />
              </label>
            </div>
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  setDraft(item.text);
                  setDueDraft(baseDue);
                  setRemindDraft(baseRemind);
                  setSaveError(null);
                  setEditing(false);
                }}
                disabled={saving}
                aria-label="Cancel edit"
              >
                <X size={13} />
                Cancel
              </Button>
              <Button
                type="button"
                size="sm"
                onClick={save}
                disabled={saving || !draft.trim()}
                aria-label="Save edit"
              >
                <Check size={13} />
                {saving ? "Saving..." : "Save"}
              </Button>
            </div>
            {saveError && (
              <p className="text-xs text-red-400" role="alert">
                {saveError}
              </p>
            )}
          </div>
        ) : (
          <>
            <button
              type="button"
              onClick={() => onToggleDone(item.id, !item.done)}
              aria-label={item.done ? "Mark task not done" : "Mark task done"}
              aria-pressed={item.done}
              className="mt-0.5 shrink-0 text-shell-text-tertiary transition-colors hover:text-accent"
            >
              {item.done ? (
                <CheckSquare size={16} className="text-accent" />
              ) : (
                <Square size={16} />
              )}
            </button>

            <div className="min-w-0 flex-1">
              <p
                className={[
                  "whitespace-pre-wrap text-sm",
                  item.done
                    ? "text-shell-text-tertiary line-through"
                    : "text-shell-text",
                ].join(" ")}
              >
                {item.text}
              </p>
              {(item.due_at || item.remind_at) && (
                <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5">
                  {item.due_at && (
                    <span
                      className={[
                        "inline-flex items-center gap-1 text-xs",
                        overdue
                          ? "font-medium text-red-400"
                          : "text-shell-text-tertiary",
                      ].join(" ")}
                    >
                      <Clock size={10} className="shrink-0" />
                      {formatDueDate(item.due_at)}
                      {overdue && " · Overdue"}
                    </span>
                  )}
                  {item.remind_at && (
                    <span
                      aria-label="Reminder time"
                      className="inline-flex items-center gap-1 text-xs text-accent"
                    >
                      <Bell size={10} className="shrink-0" />
                      {formatDueDate(item.remind_at)}
                    </span>
                  )}
                </div>
              )}
            </div>

            <div className="flex shrink-0 items-center gap-0.5 opacity-100 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:focus-within:opacity-100">
              <button
                type="button"
                onClick={() => onMove(item.id, -1)}
                disabled={sectionIdx <= 0}
                aria-label="Move task up"
                className="rounded p-1 text-shell-text-tertiary transition-colors hover:text-shell-text disabled:opacity-30"
              >
                <ChevronUp size={14} />
              </button>
              <button
                type="button"
                onClick={() => onMove(item.id, 1)}
                disabled={sectionIdx < 0 || sectionIdx >= sectionItems.length - 1}
                aria-label="Move task down"
                className="rounded p-1 text-shell-text-tertiary transition-colors hover:text-shell-text disabled:opacity-30"
              >
                <ChevronDown size={14} />
              </button>
              <button
                type="button"
                onClick={openEdit}
                aria-label="Edit task"
                className="rounded-md p-1 text-shell-text-tertiary transition-colors hover:text-shell-text"
              >
                <Pencil size={14} />
              </button>
              <button
                type="button"
                onClick={() => onDelete(item.id)}
                aria-label="Delete task"
                className="rounded-md p-1 text-shell-text-tertiary transition-colors hover:text-red-400"
              >
                <Trash2 size={14} />
              </button>
            </div>
          </>
        )}
      </div>
      {item.author && (
        <span className="pl-1 text-[11px] text-shell-text-tertiary">
          {item.author} · {relativeTime(item.created_at)}
        </span>
      )}
    </li>
  );
}
