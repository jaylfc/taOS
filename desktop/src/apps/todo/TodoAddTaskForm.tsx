import { useState } from "react";
import { CalendarClock, Plus } from "lucide-react";
import { PillButton } from "@/components/look";
import { TIME_FIELD } from "./timeField";
import { useIsMobile } from "@/hooks/use-is-mobile";

function summary(value: string): string {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function TodoAddTaskForm({
  newText,
  setNewText,
  newDueAt,
  setNewDueAt,
  newRemindAt,
  setNewRemindAt,
  adding,
  onAdd,
}: {
  newText: string;
  setNewText: (v: string) => void;
  newDueAt: string;
  setNewDueAt: (v: string) => void;
  newRemindAt: string;
  setNewRemindAt: (v: string) => void;
  adding: boolean;
  onAdd: () => void;
}) {
  const isMobile = useIsMobile();
  const [open, setOpen] = useState(false);
  const hasValue = !!(newDueAt || newRemindAt);
  const details = [newDueAt ? `Due ${summary(newDueAt)}` : "", newRemindAt ? `Remind ${summary(newRemindAt)}` : ""]
    .filter(Boolean)
    .join(" · ");

  const fields = (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
      <label className="flex flex-col gap-1 text-xs text-shell-text/70">
        <span>Due</span>
        <input
          type="datetime-local"
          value={newDueAt}
          onChange={(e) => setNewDueAt(e.target.value)}
          aria-label="New task due date"
          className={TIME_FIELD}
        />
      </label>
      <label className="flex flex-col gap-1 text-xs text-shell-text/70">
        <span>Remind</span>
        <input
          type="datetime-local"
          value={newRemindAt}
          onChange={(e) => setNewRemindAt(e.target.value)}
          aria-label="New task reminder"
          className={TIME_FIELD}
        />
      </label>
    </div>
  );

  return (
    <div className="flex flex-col gap-2">
      <div className="flex gap-2">
        <input
          type="text"
          value={newText}
          onChange={(e) => setNewText(e.target.value)}
          placeholder="Add a task..."
          aria-label="New task text"
          maxLength={20000}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void onAdd();
            }
          }}
          className="min-w-0 flex-1 rounded-xl bg-shell-surface-active px-3 py-2 text-sm text-shell-text placeholder:text-shell-text/70 outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
        {isMobile && (
          <button
            type="button"
            aria-label="Due and reminder"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
            className={[
              "inline-flex h-11 min-w-11 shrink-0 items-center justify-center gap-1.5 rounded-xl px-3 text-xs font-medium transition-colors",
              hasValue || open ? "bg-accent-soft text-accent" : "bg-shell-surface-active text-shell-text/70",
            ].join(" ")}
          >
            <CalendarClock size={15} aria-hidden="true" />
            <span className="sr-only sm:not-sr-only">{hasValue && !open ? "Set" : "Time"}</span>
          </button>
        )}
        <PillButton
          type="button"
          variant="primary"
          onClick={onAdd}
          disabled={adding || !newText.trim()}
          aria-label="Add task"
        >
          <Plus size={13} />
          {adding ? "Adding..." : "Add"}
        </PillButton>
      </div>
      {isMobile ? (
        <>
          {open && fields}
          {!open && details && (
            <p className="text-xs text-shell-text/70">{details}</p>
          )}
        </>
      ) : (
        fields
      )}
    </div>
  );
}
