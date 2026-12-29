import { useState } from "react";
import { projectsApi, type ProjectMember } from "@/lib/projects";
import { canvasApi } from "../canvas/canvas-api";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { withCsrf } from "@/lib/csrf";
import { frameworkLabel } from "./names";
import { Avatar, useMenu } from "@/components/look";
import { BOX } from "../shell/form";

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
  const [failed, setFailed] = useState("");
  async function attempt(what: string, step: () => Promise<unknown>) {
    setFailed("");
    try {
      await step();
    } catch (err) {
      console.error(what, err);
      setFailed(what);
    }
    onRefresh();
    onChanged();
  }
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
  const menu = useMenu(() => [
    ...(canRename ? [{ label: "Rename", action: () => { setNameDraft(label); setRenaming(true); } }] : []),
    { label: "Remove from project", action: () => setConfirmRemove(true) },
  ]);
  return (
    <li {...menu.bind} className="flex min-h-14 flex-wrap items-center gap-x-3.5 gap-y-2 py-2.5">
      {menu.node}
      <Avatar id={member.member_id} person={member.member_kind === "human"} size="row" />
      <div className="min-w-0 flex-1 basis-40">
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
              className="h-9 w-48 rounded-full bg-shell-surface-active px-3 text-sm"
            />
            <button
              type="button"
              onClick={saveRename}
              disabled={savingRename}
              className="text-xs min-h-8 rounded-full bg-accent px-3 font-semibold text-on-accent max-md:min-h-11 disabled:opacity-50"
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
              className="text-xs min-h-8 rounded-full bg-shell-surface-active px-3 max-md:min-h-11"
            >
              Cancel
            </button>
          </div>
        ) : (
          <div className="flex min-w-0 items-center gap-1 text-sm font-semibold [overflow-wrap:anywhere]" title={hint || member.member_id}>
            {emoji && <span aria-hidden>{emoji}</span>}
            <span>{label}</span>
            {canRename && (
              <button
                type="button"
                onClick={() => {
                  setNameDraft(label);
                  setRenaming(true);
                }}
                className="size-8 shrink-0 rounded-full text-shell-text/70 hover:bg-shell-surface-hover max-md:size-11"
                aria-label={`Rename ${label}`}
                title="Rename"
              >
                ✎
              </button>
            )}
            {isExternal && (
              <span className="ml-1 shrink-0 rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] font-semibold">
                external
              </span>
            )}
            {typeLabel && (
              <span
                className="ml-1 shrink-0 rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] font-semibold"
                title="Agent type"
              >
                {typeLabel}
              </span>
            )}
            {isLead && (
              <span className="ml-1 text-xs font-semibold text-accent-strong" aria-label="Lead agent">
                ★ Lead
              </span>
            )}
          </div>
        )}
        {failed && <div role="alert" className="text-[13px] text-shell-danger">{failed}.</div>}
        {renameError && <div className="text-xs text-shell-danger">{renameError}</div>}
        {member.member_kind === "clone" && (
          <div className="text-xs text-shell-text/70">clone · {member.memory_seed}</div>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 md:flex-nowrap">
        {isAgent && (
          <label
            className="inline-flex min-h-9 items-center gap-1.5 max-md:min-h-11"
            title="When on, this agent can read (list, stream, snapshot) the canvas."
          >
            <input
              type="checkbox"
              className={BOX}
              checked={!!member.can_read_canvas}
              aria-label={`Can read canvas for ${label}`}
              onChange={async (e) => {
                const on = e.target.checked;
                await attempt(`Could not change what ${label} may read`, () => canvasApi.setPermission(projectId, member.member_id, "read", on));
              }}
            />
            <span className="text-xs">Can read canvas</span>
          </label>
        )}
        {isAgent && (
          <label
            className="inline-flex min-h-9 items-center gap-1.5 max-md:min-h-11"
            title="When off, this agent can add new elements but cannot modify or delete existing ones."
          >
            <input
              type="checkbox"
              className={BOX}
              checked={!!member.can_edit_canvas}
              aria-label={`Can edit canvas for ${label}`}
              onChange={async (e) => {
                const on = e.target.checked;
                await attempt(`Could not change what ${label} may edit`, () => canvasApi.setPermission(projectId, member.member_id, "edit", on));
              }}
            />
            <span className="text-xs">Can edit canvas</span>
          </label>
        )}
        <button
          type="button"
          onClick={() => setConfirmRemove(true)}
          className="min-h-8 rounded-full bg-shell-surface-active px-3 text-xs font-semibold text-shell-danger max-md:min-h-11"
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
          await attempt(`Could not remove ${label}`, () => projectsApi.members.remove(projectId, member.member_id));
        }}
      />
    </li>
  );
}
