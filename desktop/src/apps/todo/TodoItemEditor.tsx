import { PillButton } from "@/components/look";
import { TIME_FIELD } from "./timeField";
import { Check, X } from "lucide-react";

export function TodoItemEditor({
  draft,
  setDraft,
  dueDraft,
  setDueDraft,
  remindDraft,
  setRemindDraft,
  saving,
  saveError,
  onSave,
  onCancel,
}: {
  draft: string;
  setDraft: (v: string) => void;
  dueDraft: string;
  setDueDraft: (v: string) => void;
  remindDraft: string;
  setRemindDraft: (v: string) => void;
  saving: boolean;
  saveError: string | null;
  onSave: () => void;
  onCancel: () => void;
}) {
  return (
    <div className="flex flex-1 flex-col gap-2">
      <textarea
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        rows={2}
        maxLength={20000}
        aria-label="Edit task text"
        autoFocus
        disabled={saving}
        className="resize-none rounded-xl bg-shell-surface-active px-3 py-2 text-sm text-shell-text placeholder:text-shell-text/70 outline-none focus-visible:ring-2 focus-visible:ring-accent"
      />
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-xs text-shell-text/70">
          <span>Due</span>
          <input
            type="datetime-local"
            value={dueDraft}
            onChange={(e) => setDueDraft(e.target.value)}
            aria-label="Edit task due date"
            disabled={saving}
            className={TIME_FIELD}
          />
        </label>
        <label className="flex flex-col gap-1 text-xs text-shell-text/70">
          <span>Remind</span>
          <input
            type="datetime-local"
            value={remindDraft}
            onChange={(e) => setRemindDraft(e.target.value)}
            aria-label="Edit task reminder"
            disabled={saving}
            className={TIME_FIELD}
          />
        </label>
      </div>
      <div className="flex justify-end gap-2">
        <PillButton
          type="button"
          onClick={onCancel}
          disabled={saving}
          aria-label="Cancel edit"
        >
          <X size={13} />
          Cancel
        </PillButton>
        <PillButton
          type="button"
          variant="primary"
          onClick={onSave}
          disabled={saving || !draft.trim()}
          aria-label="Save edit"
        >
          <Check size={13} />
          {saving ? "Saving..." : "Save"}
        </PillButton>
      </div>
      {saveError && (
        <p className="text-xs text-shell-danger" role="alert">
          {saveError}
        </p>
      )}
    </div>
  );
}
