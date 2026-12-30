import { useState, useEffect } from "react";
import { CheckCircle, XCircle, PauseCircle, PlayCircle, ShieldOff, ScrollText, UserPlus, Pencil } from "lucide-react";
import { PillButton, useMenu } from "@/components/look";
import { Ask, type Question } from "../Ask";
import { capital } from "../agent-state";
import { FIELD, CARD, DANGER_TEXT, QUIET_TEXT } from "../look";
import { stripAt, relativeTime, STATUS_STYLES, type RegistryEntry } from "./types";
import { PendingScopeRequests } from "./PendingScopeRequests";
import { ProjectGrantsPanel } from "./ProjectGrantsPanel";

export function RegistryEntryRow({
  entry,
  isAdmin,
  currentUserId,
  onAction,
  onAssign,
  onGrants,
  onPatchHandle,
  onRevoke,
}: {
  entry: RegistryEntry;
  isAdmin: boolean;
  currentUserId: string;
  onAction: (id: string, action: "approve" | "reject" | "suspend" | "reactivate" | "revoke") => Promise<void>;
  onAssign: (entry: RegistryEntry) => void;
  onGrants: (entry: RegistryEntry) => void;
  onPatchHandle: (id: string, handle: string) => Promise<void>;
  onRevoke: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editingHandle, setEditingHandle] = useState(false);
  const [handleDraft, setHandleDraft] = useState(stripAt(entry.handle));
  const [savingHandle, setSavingHandle] = useState(false);
  const [handleErr, setHandleErr] = useState<string | null>(null);
  const isOwner = entry.user_id === currentUserId;
  const canEditHandle = isAdmin || isOwner;
  const canRevoke = (isAdmin || isOwner) && (entry.status === "active" || entry.status === "suspended");
  // The server lets only an administrator read held scopes and assign.
  const canAssign = isAdmin && entry.status === "active";

  const [question, setQuestion] = useState<Question | null>(null);

  useEffect(() => {
    setHandleDraft(stripAt(entry.handle));
  }, [entry.handle]);

  async function saveHandle() {
    const trimmed = stripAt(handleDraft.trim());
    if (trimmed === stripAt(entry.handle)) {
      setEditingHandle(false);
      setHandleErr(null);
      return;
    }
    setSavingHandle(true);
    setHandleErr(null);
    try {
      await onPatchHandle(entry.canonical_id, trimmed);
      setEditingHandle(false);
    } catch (e: unknown) {
      setHandleErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSavingHandle(false);
    }
  }

  async function act(action: "approve" | "reject" | "suspend" | "reactivate" | "revoke") {
    setBusy(true);
    setErr(null);
    try {
      await onAction(entry.canonical_id, action);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const who = stripAt(entry.display_name) || entry.canonical_id;

  /** Taking access away for good is asked first. */
  function ask(action: "reject" | "revoke", confirm: string, message: string) {
    setQuestion({
      title: `${confirm} "${who}"?`,
      message,
      confirm,
      danger: true,
      run: async () => {
        try {
          await onAction(entry.canonical_id, action);
          return null;
        } catch (e: unknown) {
          return e instanceof Error ? e.message : String(e);
        }
      },
    });
  }
  const askReject = () =>
    ask("reject", "Reject", `${who} gets no access to taOS. This page has no way to take a rejection back.`);
  const askRevoke = () =>
    ask(
      "revoke",
      "Revoke",
      `${who} stops working with taOS: its sign-in token is refused and it loses its access. This cannot be undone; to use it again it has to be registered anew.`,
    );
  const actions = [
    { id: "approve", show: entry.status === "pending" && isAdmin, label: "Approve", name: `Approve ${who}`, icon: CheckCircle, run: () => void act("approve") },
    { id: "reject", show: entry.status === "pending" && isAdmin, label: "Reject", name: `Reject ${who}`, icon: XCircle, danger: true, run: askReject },
    { id: "suspend", show: entry.status === "active" && isAdmin, label: "Suspend", name: `Suspend ${who}`, icon: PauseCircle, run: () => void act("suspend") },
    { id: "reactivate", show: entry.status === "suspended" && isAdmin, label: "Reactivate", name: `Reactivate ${who}`, icon: PlayCircle, run: () => void act("reactivate") },
    { id: "assign", show: canAssign, label: "Assign to project", name: `Assign ${who} to project`, title: "Assign to project", icon: UserPlus, run: () => onAssign(entry) },
    { id: "grants", show: isAdmin && entry.status === "active", label: "Grants", name: `Manage grants for ${who}`, title: "Manage grants", icon: ScrollText, run: () => onGrants(entry) },
    { id: "revoke", show: canRevoke, label: "Revoke", name: `Revoke ${who}`, icon: ShieldOff, danger: true, run: askRevoke },
  ].filter((a) => a.show);
  const menu = useMenu(() => [
    ...(canEditHandle ? [{ label: "Edit handle", action: () => setEditingHandle(true) }] : []),
    ...actions.map((a) => ({ label: a.title ?? a.label, action: a.run, disabled: busy })),
  ]);
  const cancelHandle = () => {
    setHandleDraft(stripAt(entry.handle));
    setEditingHandle(false);
    setHandleErr(null);
  };

  return (
    <div {...menu.bind} className={`${CARD} flex min-w-0 flex-col gap-2 px-4 py-3`}>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="min-w-0 truncate text-[15px] font-semibold">
            {stripAt(entry.display_name || entry.handle || entry.framework)}
          </span>
          <span
            className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-semibold ${STATUS_STYLES[entry.status] ?? ""}`}
            aria-label={`Status: ${capital(entry.status)}`}
          >
            {capital(entry.status)}
          </span>
          <span className={`text-xs ${QUIET_TEXT}`}>{entry.framework}</span>
        </div>
        <div className={`mt-0.5 flex min-w-0 flex-wrap items-center gap-x-3 text-xs ${QUIET_TEXT}`}>
          <code className="max-w-full truncate font-mono text-xs" title={entry.canonical_id}>
            {entry.canonical_id}
          </code>
          <span>registered {relativeTime(entry.registered_at)}</span>
          {isAdmin && <span>by {entry.user_id}</span>}
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <span className={`text-[13px] ${QUIET_TEXT}`}>
            {entry.handle ? `@${stripAt(entry.handle)}` : "no handle"}
          </span>
          {canEditHandle && (
            editingHandle ? (
              <>
                <input
                  value={handleDraft}
                  aria-label="Agent handle"
                  onChange={(e) => setHandleDraft(e.target.value)}
                  className={`${FIELD} !w-48`}
                  autoFocus
                  onKeyDown={(e) => {
                    // A key that ends or cancels a text composition is not ours.
                    if (e.nativeEvent.isComposing) return;
                    if (e.key === "Enter") saveHandle();
                    if (e.key === "Escape") cancelHandle();
                  }}
                  disabled={savingHandle}
                />
                <PillButton icon={CheckCircle} accessibleName="Save handle" title="Save handle" onClick={saveHandle} disabled={savingHandle}>
                  Save
                </PillButton>
                <PillButton title="Cancel" onClick={cancelHandle} disabled={savingHandle}>Cancel</PillButton>
              </>
            ) : (
              <PillButton icon={Pencil} accessibleName="Edit handle" title="Edit handle" onClick={() => setEditingHandle(true)}>
                Edit handle
              </PillButton>
            )
          )}
          {handleErr && (
            <span className={`text-[13px] ${DANGER_TEXT}`} role="alert">{handleErr}</span>
          )}
        </div>
      </div>
      {actions.length > 0 && (
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Registry actions">
          {actions.map((a) => (
            <PillButton key={a.id} icon={a.icon} danger={a.danger} accessibleName={a.name} title={a.title ?? a.label} onClick={a.run} disabled={busy}>
              {a.label}
            </PillButton>
          ))}
        </div>
      )}
      {err && (
        <p className={`m-0 text-[13px] ${DANGER_TEXT}`} role="alert">{err}</p>
      )}
      {entry.status === "active" && (isAdmin || isOwner) && (
        <PendingScopeRequests
          canonicalId={entry.canonical_id}
          agentLabel={stripAt(entry.display_name) || entry.canonical_id}
        />
      )}
      {entry.status === "active" && isAdmin && (
        <ProjectGrantsPanel
          canonicalId={entry.canonical_id}
          agentLabel={stripAt(entry.display_name) || entry.canonical_id}
          onRevoked={onRevoke}
        />
      )}
      {question && <Ask question={question} onClose={() => setQuestion(null)} />}
      {menu.node}
    </div>
  );
}
