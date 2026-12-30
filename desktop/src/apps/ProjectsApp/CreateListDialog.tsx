import { useState } from "react";
import { projectsApi } from "@/lib/projects";
import { Dialog, PillButton } from "@/components/look";
import { FIELD, LABEL } from "./shell/form";

interface CreateListDialogProps {
  projectId: string;
  onClose: () => void;
  onCreated: (listId: string) => void;
}

export function CreateListDialog({ projectId, onClose, onCreated }: CreateListDialogProps) {
  const [title, setTitle] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = title.trim();
    if (!trimmed) return;
    setSubmitting(true);
    setError(null);
    try {
      const created = await projectsApi.lists.create(projectId, { title: trimmed });
      onCreated(created.id);
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog title="New list" onClose={onClose} busy={submitting} className="w-[32rem]">
      <form onSubmit={onSubmit} className="flex flex-col gap-3">
                <label className={LABEL}>
          Name
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            type="text"
            autoFocus
            required
            className={FIELD}
          />
        </label>
        {error && <div role="alert" className="text-sm text-shell-danger">{error}</div>}
        <div className="flex justify-end gap-2">
          <PillButton type="button" onClick={onClose}>
            Cancel
          </PillButton>
          <PillButton type="submit" disabled={submitting} variant="primary">
            {submitting ? "Creating…" : "Create"}
          </PillButton>
        </div>
      </form>
    </Dialog>
  );
}
