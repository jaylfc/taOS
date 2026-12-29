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
type Unsaved = "saving" | "failed";

const STATUS_WORD: Record<string, string> = { open: "Ready", claimed: "Being worked on", closed: "Done" };
const PRIORITY_WORD = ["Urgent", "High", "Normal", "Low"];

export function MetadataPane({ projectId, task, onUpdated }: MetadataPaneProps) {
  const [editing, setEditing] = useState<FieldKey | null>(null);
  // a field whose value the server does not have yet keeps what was typed
  const [unsaved, setUnsaved] = useState<Partial<Record<FieldKey, Unsaved>>>({});
  const mark = (key: FieldKey, state?: Unsaved) => setUnsaved((u) => ({ ...u, [key]: state }));
  // another field may have been opened in the meantime: it stays open
  const done = (key: FieldKey) => setEditing((open) => (open === key ? null : open));
  const cancel = (key: FieldKey) => { mark(key); done(key); };

  const save = async (key: FieldKey, patch: Partial<ProjectTask>) => {
    mark(key, "saving");
    try {
      const updated = await projectsApi.tasks.update(projectId, task.id, patch);
      onUpdated(updated as unknown as Task);
      mark(key);
      done(key);
    } catch (err) {
      console.error("saving the field failed", err);
      mark(key, "failed");
    }
  };

  return (
    <aside className="board-meta">
      {Object.values(unsaved).includes("failed") && <p role="alert">Could not save. What you typed is kept.</p>}
      <Field label="Status" value={STATUS_WORD[task.status] ?? task.status} />
      <Field
        label="Priority"
        value={String(task.priority)}
        shown={PRIORITY_WORD[task.priority]}
        editing={editing === "priority"}
        unsaved={unsaved.priority}
        onEdit={() => setEditing("priority")}
        onCancel={() => cancel("priority")}
        onSave={(v) => {
          const n = Number(v);
          if (!Number.isFinite(n) || n < 0 || n > 3) { cancel("priority"); return; }
          void save("priority", { priority: n });
        }}
      />
      <Field
        label="Assignee"
        value={task.assignee_id ?? "—"}
        editing={editing === "assignee"}
        unsaved={unsaved.assignee}
        onEdit={() => setEditing("assignee")}
        onCancel={() => cancel("assignee")}
        onSave={(v) => void save("assignee", { assignee_id: v.trim() || null })}
      />
      <Field
        label="Labels"
        value={task.labels.join(", ")}
        editing={editing === "labels"}
        unsaved={unsaved.labels}
        onEdit={() => setEditing("labels")}
        onCancel={() => cancel("labels")}
        onSave={(v) => void save("labels", { labels: v.split(",").map(s => s.trim()).filter(Boolean) })}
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
  unsaved?: Unsaved;
  onEdit?: () => void;
  onCancel?: () => void;
  onSave?: (v: string) => void;
}

function Field({ label, value, shown, editing, unsaved, onEdit, onCancel, onSave }: FieldProps) {
  const [draft, setDraft] = useState(value);
  const committedRef = useRef(false);
  const typedRef = useRef(false);
  // A live change shows at once, but never replaces what somebody is typing.
  useEffect(() => {
    if (!editing && !unsaved) typedRef.current = false;
    if (!typedRef.current) setDraft(value);
  }, [value, editing, unsaved]);
  useEffect(() => { if (editing) committedRef.current = false; }, [editing]);
  // after a failed save, leaving the field tries again
  useEffect(() => { if (unsaved === "failed") committedRef.current = false; }, [unsaved]);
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
