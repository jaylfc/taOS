import { useState, useEffect } from "react";
import { CheckCircle, XCircle, PauseCircle, PlayCircle, ShieldOff, ScrollText, UserPlus, Pencil } from "lucide-react";
import { Button, Card, Input } from "@/components/ui";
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
  const canAssign = (isAdmin || isOwner) && entry.status === "active";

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

  return (
    <Card className="flex flex-col gap-2 px-4 py-3">
      <div className="flex items-center gap-3 flex-wrap">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-medium text-sm truncate">
              {stripAt(entry.display_name || entry.handle || entry.framework)}
            </span>
            <span
              className={`inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium border ${STATUS_STYLES[entry.status] ?? STATUS_STYLES.revoked}`}
              aria-label={`Status: ${entry.status}`}
            >
              {entry.status}
            </span>
            <span className="text-[11px] text-shell-text-tertiary">{entry.framework}</span>
          </div>
          <div className="flex items-center gap-3 mt-0.5 flex-wrap">
            <code
              className="text-[10px] text-shell-text-tertiary font-mono truncate max-w-[220px]"
              title={entry.canonical_id}
            >
              {entry.canonical_id}
            </code>
            <span className="text-[11px] text-shell-text-tertiary">
              registered {relativeTime(entry.registered_at)}
            </span>
            {isAdmin && (
              <span className="text-[11px] text-shell-text-tertiary">
                by {entry.user_id}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 mt-1">
            <span className="text-[11px] text-shell-text-tertiary">
              {entry.handle ? `@${stripAt(entry.handle)}` : "no handle"}
            </span>
            {canEditHandle && (
              editingHandle ? (
                <>
                  <Input
                    value={handleDraft}
                    aria-label="Agent handle"
                    onChange={(e) => setHandleDraft(e.target.value)}
                    className="h-7 text-xs w-40"
                    autoFocus
                    onKeyDown={(e) => {
                      if (e.key === "Enter") saveHandle();
                      if (e.key === "Escape") {
                        setHandleDraft(stripAt(entry.handle));
                        setEditingHandle(false);
                        setHandleErr(null);
                      }
                    }}
                    disabled={savingHandle}
                  />
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7 hover:bg-emerald-500/15 hover:text-emerald-400"
                    onClick={saveHandle}
                    disabled={savingHandle}
                    title="Save handle"
                  >
                    <CheckCircle size={14} />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7 hover:bg-zinc-500/15 hover:text-zinc-400"
                    onClick={() => {
                      setHandleDraft(stripAt(entry.handle));
                      setEditingHandle(false);
                      setHandleErr(null);
                    }}
                    disabled={savingHandle}
                    title="Cancel"
                  >
                    <XCircle size={14} />
                  </Button>
                </>
              ) : (
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7 hover:bg-white/[0.06] hover:text-shell-text"
                  onClick={() => setEditingHandle(true)}
                  title="Edit handle"
                >
                  <Pencil size={12} />
                </Button>
              )
            )}
            {handleErr && (
              <span className="text-[11px] text-red-400" role="alert">{handleErr}</span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0" role="group" aria-label="Registry actions">
          {entry.status === "pending" && isAdmin && (
            <>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7 hover:bg-emerald-500/15 hover:text-emerald-400"
                onClick={() => act("approve")}
                disabled={busy}
                aria-label={`Approve ${stripAt(entry.display_name) || entry.canonical_id}`}
                title="Approve"
              >
                <CheckCircle size={14} />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7 hover:bg-red-500/15 hover:text-red-400"
                onClick={() => act("reject")}
                disabled={busy}
                aria-label={`Reject ${stripAt(entry.display_name) || entry.canonical_id}`}
                title="Reject"
              >
                <XCircle size={14} />
              </Button>
            </>
          )}
          {entry.status === "active" && isAdmin && (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-orange-500/15 hover:text-orange-400"
              onClick={() => act("suspend")}
              disabled={busy}
              aria-label={`Suspend ${stripAt(entry.display_name) || entry.canonical_id}`}
              title="Suspend"
            >
              <PauseCircle size={14} />
            </Button>
          )}
          {entry.status === "suspended" && isAdmin && (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-emerald-500/15 hover:text-emerald-400"
              onClick={() => act("reactivate")}
              disabled={busy}
              aria-label={`Reactivate ${stripAt(entry.display_name) || entry.canonical_id}`}
              title="Reactivate"
            >
              <PlayCircle size={14} />
            </Button>
          )}
          {canRevoke && (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-red-500/15 hover:text-red-400"
              onClick={() => act("revoke")}
              disabled={busy}
              aria-label={`Revoke ${stripAt(entry.display_name) || entry.canonical_id}`}
              title="Revoke"
            >
              <ShieldOff size={14} />
            </Button>
          )}
          {canAssign && (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-blue-500/15 hover:text-blue-400"
              onClick={() => onAssign(entry)}
              disabled={busy}
              aria-label={`Assign ${stripAt(entry.display_name) || entry.canonical_id} to project`}
              title="Assign to project"
            >
              <UserPlus size={14} />
            </Button>
          )}
          {isAdmin && entry.status === "active" && (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-purple-500/15 hover:text-purple-400"
              onClick={() => onGrants(entry)}
              disabled={busy}
              aria-label={`Manage grants for ${stripAt(entry.display_name) || entry.canonical_id}`}
              title="Manage grants"
            >
              <ScrollText size={14} />
            </Button>
          )}
        </div>
      </div>
      {err && (
        <p className="text-[11px] text-red-400" role="alert">{err}</p>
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
    </Card>
  );
}
