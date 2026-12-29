import { useEffect, useRef, useState } from "react";
import { projectsApi } from "../../../../lib/projects";
import type { ProjectTask } from "../../../../lib/projects";
import type { Task } from "../types";

export interface MetadataPaneProps {
  projectId: string;
  task: Task;
  onUpdated: (t: Task) => void;
}

type FieldKey = "priority" | "assignee" | "labels";

const STATUS_WORD: Record<string, string> = { open: "Ready", claimed: "Being worked on", closed: "Done" };
const PRIORITY_WORD = ["Urgent", "High", "Normal", "Low"];

export function MetadataPane({ projectId, task, onUpdated }: MetadataPaneProps) {
  const [editing, setEditing] = useState<FieldKey | null>(null);
  const [failed, setFailed] = useState(false);

  const save = async (patch: Partial<ProjectTask>) => {
    setFailed(false);
    try {
      const updated = await projectsApi.tasks.update(projectId, task.id, patch);
      onUpdated(updated as unknown as Task);
    } catch (err) {
      console.error("saving the field failed", err);
      setFailed(true);
    }
    setEditing(null);
  };

  return (
    <aside className="board-meta">
      {failed && <p role="alert">Could not save. The card shows what is saved.</p>}
      <Field label="Status" value={STATUS_WORD[task.status] ?? task.status} />
      <Field
        label="Priority"
        value={String(task.priority)}
        shown={PRIORITY_WORD[task.priority]}
        editing={editing === "priority"}
        onEdit={() => setEditing("priority")}
        onCancel={() => setEditing(null)}
        onSave={(v) => {
          const n = Number(v);
          if (!Number.isFinite(n) || n < 0 || n > 3) { setEditing(null); return; }
          void save({ priority: n });
        }}
      />
      <Field
        label="Assignee"
        value={task.assignee_id ?? "—"}
        editing={editing === "assignee"}
        onEdit={() => setEditing("assignee")}
        onCancel={() => setEditing(null)}
        onSave={(v) => save({ assignee_id: v.trim() || null })}
      />
      <Field
        label="Labels"
        value={task.labels.join(", ")}
        editing={editing === "labels"}
        onEdit={() => setEditing("labels")}
        onCancel={() => setEditing(null)}
        onSave={(v) => save({ labels: v.split(",").map(s => s.trim()).filter(Boolean) })}
      />
    </aside>
  );
}

interface FieldProps {
  label: string;
  value: string;
  /** What reads on the card, when the edited value is a number. */
  shown?: string;
  editing?: boolean;
  onEdit?: () => void;
  onCancel?: () => void;
  onSave?: (v: string) => void;
}

function Field({ label, value, shown, editing, onEdit, onCancel, onSave }: FieldProps) {
  const [draft, setDraft] = useState(value);
  const committedRef = useRef(false);
  const typedRef = useRef(false);
  // A live change shows at once, but never replaces what somebody is typing.
  useEffect(() => {
    if (!editing) typedRef.current = false;
    if (!typedRef.current) setDraft(value);
  }, [value, editing]);
  useEffect(() => { if (editing) committedRef.current = false; }, [editing]);
  return (
    <div>
      <h4>{label}</h4>
      {editing ? (
        <input
          autoFocus
          value={draft}
          onChange={(e) => { typedRef.current = true; setDraft(e.target.value); }}
          onBlur={() => { if (committedRef.current) return; committedRef.current = true; onSave?.(draft); }}
          onKeyDown={(e) => {
            if (e.key === "Enter") { committedRef.current = true; onSave?.(draft); }
            else if (e.key === "Escape") { committedRef.current = true; setDraft(value); onCancel?.(); }
          }}
          aria-label={label}
        />
      ) : (
        <span
          role={onEdit ? "button" : undefined}
          tabIndex={onEdit ? 0 : undefined}
          onClick={onEdit}
          onKeyDown={(e) => { if (onEdit && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onEdit(); } }}
        >
          {shown ?? value}
        </span>
      )}
    </div>
  );
}
