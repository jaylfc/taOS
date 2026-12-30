import { useState } from "react";
import { projectsApi, type ElementType } from "@/lib/projects";
import { ELEMENT_TYPES, ELEMENT_TYPE_ORDER } from "./types";
import { Dialog, PillButton } from "@/components/look";
import { FIELD, LABEL } from "../shell/form";

const slugify = (s: string) =>
  s.toLowerCase().trim().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");

export interface ElementCreateDialogProps {
  projectId: string;
  /** Member/agent options for the optional owner picker. */
  memberOptions: { id: string; label: string }[];
  onClose: () => void;
  onCreated: () => void;
}

export function ElementCreateDialog({
  projectId,
  memberOptions,
  onClose,
  onCreated,
}: ElementCreateDialogProps) {
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [type, setType] = useState<string>("generic");
  const [assigneeId, setAssigneeId] = useState<string>("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    const trimmedName = name.trim();
    if (!trimmedName) {
      setError("Name is required.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await projectsApi.elements.create(projectId, {
        name: trimmedName,
        slug: slug.trim() || slugify(trimmedName),
        type: (type || "generic") as ElementType,
        assignee_id: assigneeId || null,
        description: description.trim(),
      });
      onCreated();
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog title="New element" label="Create element" onClose={onClose} busy={submitting} className="w-[32rem]">
      <form onSubmit={onSubmit} className="flex flex-col gap-3">
                <label className={LABEL}>
          Name
          <input
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              if (!slugTouched) setSlug(slugify(e.target.value));
            }}
            autoFocus
            className={FIELD}
          />
        </label>
        <label className={LABEL}>
          Slug
          <input
            value={slug}
            onChange={(e) => {
              setSlug(e.target.value);
              setSlugTouched(true);
            }}
            pattern="[a-z0-9-]+"
            className={FIELD}
          />
        </label>
        <label className={LABEL}>
          Type
          <select
            value={type}
            onChange={(e) => setType(e.target.value)}
            className={FIELD}
          >
                  {ELEMENT_TYPE_ORDER.map((t) => (
                    <option key={t} value={t}>
                      {ELEMENT_TYPES[t]!.label}
                      {t === "generic" ? " (default)" : ""}
                    </option>
                  ))}
          </select>
        </label>
        <label className={LABEL}>
          Owner (optional)
          <select
            value={assigneeId}
            onChange={(e) => setAssigneeId(e.target.value)}
            className={FIELD}
          >
            <option value="">None</option>
            {memberOptions.map((m) => (
              <option key={m.id} value={m.id}>{m.label}</option>
            ))}
          </select>
        </label>
        <label className={LABEL}>
          Description
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={3}
            className={FIELD}
          />
        </label>
        {error && <div role="alert" className="mt-2 text-sm text-shell-danger">{error}</div>}
        <div className="flex justify-end gap-2">
          <PillButton
            type="button"
            onClick={onClose}
          >
            Cancel
          </PillButton>
          <PillButton
            type="submit"
            disabled={submitting}
           variant="primary">
            {submitting ? "Creating…" : "Create"}
          </PillButton>
        </div>
      </form>
    </Dialog>
  );
}
