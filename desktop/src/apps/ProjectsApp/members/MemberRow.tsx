import { useState } from "react";
import { projectsApi, type ProjectMember } from "@/lib/projects";
import { canvasApi } from "../canvas/canvas-api";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { withCsrf } from "@/lib/csrf";
import { frameworkLabel } from "./names";

export function MemberRow({
  member,
  label,
  emoji,
  hint,
  isExternal,
  framework,
  canonicalId,
  projectId,
  isLead,
  onRefresh,
  onRegistryRefresh,
  onChanged,
}: {
  member: ProjectMember;
  label: string;
  emoji?: string;
  hint?: string;
  isExternal?: boolean;
  framework?: string;
  canonicalId?: string;
  projectId: string;
  isLead?: boolean;
  onRefresh: () => void;
  onRegistryRefresh?: () => void;
  onChanged: () => void;
}) {
  const typeLabel = frameworkLabel(framework);
  const isAgent = member.member_kind === "native" || member.member_kind === "clone";
  const [confirmRemove, setConfirmRemove] = useState(false);
  // Registry-backed (external) agents can be renamed. display_name is a
  // registry-wide field, so the new name shows here and anywhere the agent
  // appears. Prefer the canonical id (member_id may be a legacy handle).
  const canRename = !!isExternal;
  const renameId = canonicalId || member.member_id;
  const [renaming, setRenaming] = useState(false);
  const [nameDraft, setNameDraft] = useState(label);
  const [renameError, setRenameError] = useState("");
  const [savingRename, setSavingRename] = useState(false);

  async function saveRename() {
    const next = nameDraft.trim();
    if (!next || next === label) {
      setRenaming(false);
      return;
    }
    setRenameError("");
    setSavingRename(true);
    try {
      const res = await fetch(
        `/api/agents/registry/${encodeURIComponent(renameId)}`,
        withCsrf({
          method: "PATCH",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ display_name: next }),
        }),
      );
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        setRenameError(data?.error || `Rename failed (${res.status})`);
        return;
      }
      setRenaming(false);
      // Reload the registry roster so the new display_name is reflected in the
      // label (the members list alone does not carry display_name).
      onRegistryRefresh?.();
      onRefresh();
      onChanged();
    } catch {
      setRenameError("Network error, please try again");
    } finally {
      setSavingRename(false);
    }
  }
  return (
    <li
      className={
        isExternal
          ? "flex flex-col gap-2 border border-zinc-700/60 bg-zinc-900/60 px-3 py-3 rounded md:flex-row md:items-center md:justify-between md:gap-4 md:py-2"
          : "flex flex-col gap-2 bg-zinc-900 px-3 py-3 rounded md:flex-row md:items-center md:justify-between md:gap-4 md:py-2"
      }
    >
      <div className="min-w-0">
        {renaming ? (
          <div className="flex items-center gap-1 text-sm">
            <input
              type="text"
              value={nameDraft}
              autoFocus
              maxLength={64}
              aria-label={`New name for ${label}`}
              onChange={(e) => setNameDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !savingRename) saveRename();
                if (e.key === "Escape") {
                  setRenaming(false);
                  setNameDraft(label);
                  setRenameError("");
                }
              }}
              className="bg-zinc-800 rounded px-2 py-0.5 text-sm w-48"
            />
            <button
              type="button"
              onClick={saveRename}
              disabled={savingRename}
              className="text-xs px-2 py-0.5 bg-blue-600 rounded hover:bg-blue-500 text-white disabled:opacity-50"
            >
              {savingRename ? "Saving..." : "Save"}
            </button>
            <button
              type="button"
              onClick={() => {
                setRenaming(false);
                setNameDraft(label);
                setRenameError("");
              }}
              className="text-xs px-2 py-0.5 bg-zinc-800 rounded hover:bg-zinc-700"
            >
              Cancel
            </button>
          </div>
        ) : (
          <div className="truncate text-sm flex items-center gap-1" title={hint || member.member_id}>
            {emoji && <span aria-hidden>{emoji}</span>}
            <span>{label}</span>
            {canRename && (
              <button
                type="button"
                onClick={() => {
                  setNameDraft(label);
                  setRenaming(true);
                }}
                className="text-[11px] text-zinc-500 hover:text-zinc-300"
                aria-label={`Rename ${label}`}
                title="Rename"
              >
                ✎
              </button>
            )}
            {isExternal && (
              <span className="ml-1 text-[10px] uppercase tracking-wide px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/25">
                external
              </span>
            )}
            {typeLabel && (
              <span
                className="ml-1 text-[10px] uppercase tracking-wide px-1.5 py-0.5 rounded bg-zinc-700/40 text-zinc-300 border border-zinc-600/40"
                title="Agent type"
              >
                {typeLabel}
              </span>
            )}
            {isLead && (
              <span className="ml-1 text-xs text-yellow-400 font-medium" aria-label="Lead agent">
                ★ Lead
              </span>
            )}
          </div>
        )}
        {renameError && <div className="text-xs text-red-400">{renameError}</div>}
        {member.member_kind === "clone" && (
          <div className="text-xs text-zinc-500">clone · {member.memory_seed}</div>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 md:flex-nowrap">
        {isAgent && (
          <label
            style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
            title="When on, this agent can read (list, stream, snapshot) the canvas."
          >
            <input
              type="checkbox"
              checked={!!member.can_read_canvas}
              aria-label={`Can read canvas for ${label}`}
              onChange={async (e) => {
                await canvasApi.setPermission(projectId, member.member_id, "read", e.target.checked);
                onRefresh();
                onChanged();
              }}
            />
            <span className="text-xs">Can read canvas</span>
          </label>
        )}
        {isAgent && (
          <label
            style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
            title="When off, this agent can add new elements but cannot modify or delete existing ones."
          >
            <input
              type="checkbox"
              checked={!!member.can_edit_canvas}
              aria-label={`Can edit canvas for ${label}`}
              onChange={async (e) => {
                await canvasApi.setPermission(projectId, member.member_id, "edit", e.target.checked);
                onRefresh();
                onChanged();
              }}
            />
            <span className="text-xs">Can edit canvas</span>
          </label>
        )}
        <button
          type="button"
          onClick={() => setConfirmRemove(true)}
          className="text-xs text-red-400 hover:underline"
          aria-label={`Remove ${label}`}
        >
          Remove
        </button>
      </div>
      <ConfirmDialog
        open={confirmRemove}
        title="Remove member"
        message={`Remove ${label} from this project? Their project access is revoked. This does not delete the agent's identity.`}
        confirmLabel="Remove"
        danger
        onCancel={() => setConfirmRemove(false)}
        onConfirm={async () => {
          setConfirmRemove(false);
          await projectsApi.members.remove(projectId, member.member_id);
          onRefresh();
          onChanged();
        }}
      />
    </li>
  );
}
