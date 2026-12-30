import { useState } from "react";
import {
  Bell,
  Clock,
  Square,
  CheckSquare,
  Pencil,
  Trash2,
  ChevronUp,
  ChevronDown,
  MoreHorizontal,
} from "lucide-react";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { RoundButton, useMenu } from "@/components/look";
import { TodoItemEditor } from "./TodoItemEditor";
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
  const isMobile = useIsMobile();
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

  const menu = useMenu(() => [
    {
      label: item.done ? "Mark task not done" : "Mark task done",
      action: () => onToggleDone(item.id, !item.done),
    },
    { label: "Edit task", action: openEdit },
    { label: "Move task up", action: () => onMove(item.id, -1), disabled: sectionIdx <= 0 },
    {
      label: "Move task down",
      action: () => onMove(item.id, 1),
      disabled: sectionIdx < 0 || sectionIdx >= sectionItems.length - 1,
    },
    { label: "Delete task", action: () => onDelete(item.id) },
  ]);

  function onRowKeyDown(e: React.KeyboardEvent<HTMLElement>) {
    if (editing) return;
    const target = e.target as HTMLElement | null;
    const inField =
      !!target &&
      (target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.tagName === "SELECT" ||
        target.isContentEditable);
    if (inField) return;
    const fromGripOrMenu = !!target?.closest("[data-task-move='true']");
    if (!fromGripOrMenu) return;
    if (e.key === "ArrowUp") {
      e.preventDefault();
      onMove(item.id, -1);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      onMove(item.id, 1);
    }
  }

  return (
    <div
      className="group flex w-full min-w-0 items-start gap-1 sm:gap-2"
      {...(editing ? {} : menu.bind)}
      onKeyDown={onRowKeyDown}
    >
      {editing ? (
        <TodoItemEditor
          draft={draft}
          setDraft={setDraft}
          dueDraft={dueDraft}
          setDueDraft={setDueDraft}
          remindDraft={remindDraft}
          setRemindDraft={setRemindDraft}
          saving={saving}
          saveError={saveError}
          onSave={save}
          onCancel={() => {
            setDraft(item.text);
            setDueDraft(baseDue);
            setRemindDraft(baseRemind);
            setSaveError(null);
            setEditing(false);
          }}
        />
      ) : (
        <>
          <button
            type="button"
            onClick={() => onToggleDone(item.id, !item.done)}
            aria-label={item.done ? "Mark task not done" : "Mark task done"}
            aria-pressed={item.done}
            className="mt-0.5 flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-shell-text/70 transition-colors hover:text-accent"
          >
            {item.done ? (
              <CheckSquare size={18} className="text-accent" />
            ) : (
              <Square size={18} />
            )}
          </button>

          <div className="flex min-h-12 min-w-0 flex-1 flex-col justify-center py-1">
            <p
              className={[
                "whitespace-pre-wrap break-words text-sm",
                item.done
                  ? "text-shell-text/70 line-through"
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
                        ? "font-medium text-shell-danger"
                        : "text-shell-text/70",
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
            {item.author && (
              <p className="mt-0.5 text-[11px] text-shell-text/70">
                {item.author} · {relativeTime(item.created_at)}
              </p>
            )}
          </div>

          {isMobile ? (
            <div className="shrink-0" data-task-move="true">
              <RoundButton
                icon={MoreHorizontal}
                label="More actions"
                aria-haspopup="menu"
                onClick={(e) => {
                  const r = e.currentTarget.getBoundingClientRect();
                  e.currentTarget.dispatchEvent(
                    new MouseEvent("contextmenu", {
                      bubbles: true,
                      clientX: r.left + r.width / 2,
                      clientY: r.bottom,
                    }),
                  );
                }}
              />
            </div>
          ) : (
            <div className="flex shrink-0 items-center gap-0.5" data-task-move="true">
              <button
                type="button"
                onClick={() => onMove(item.id, -1)}
                disabled={sectionIdx <= 0}
                aria-label="Move task up"
                className="inline-flex h-11 w-11 items-center justify-center rounded-md text-shell-text/70 transition-colors hover:text-shell-text disabled:opacity-30"
              >
                <ChevronUp size={16} />
              </button>
              <button
                type="button"
                onClick={() => onMove(item.id, 1)}
                disabled={sectionIdx < 0 || sectionIdx >= sectionItems.length - 1}
                aria-label="Move task down"
                className="inline-flex h-11 w-11 items-center justify-center rounded-md text-shell-text/70 transition-colors hover:text-shell-text disabled:opacity-30"
              >
                <ChevronDown size={16} />
              </button>
              <button
                type="button"
                onClick={openEdit}
                aria-label="Edit task"
                className="inline-flex h-11 w-11 items-center justify-center rounded-md text-shell-text/70 transition-colors hover:text-shell-text"
              >
                <Pencil size={16} />
              </button>
              <button
                type="button"
                onClick={() => onDelete(item.id)}
                aria-label="Delete task"
                className="inline-flex h-11 w-11 items-center justify-center rounded-md text-shell-text/70 transition-colors hover:text-shell-danger"
              >
                <Trash2 size={16} />
              </button>
            </div>
          )}
        </>
      )}
      {menu.node}
    </div>
  );
}
