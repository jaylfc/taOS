import { useState } from "react";
import { ChevronRight, ShieldCheck, RefreshCw, Archive } from "lucide-react";
import { AssignAgentToProjectDialog } from "./AssignAgentToProjectDialog";
import { AgentGrantsPanel } from "./AgentGrantsPanel";
import { InviteAgentDialog } from "@/apps/ProjectsApp/InviteAgentDialog";
import { PendingAgentInvites } from "./PendingAgentInvites";
import { type RegistryEntry } from "./registry/types";
import { useRegistry } from "./registry/use-registry";
import { RegistryEntryRow } from "./registry/RegistryEntryRow";
import { GovernanceAuditPanel } from "./registry/GovernanceAuditPanel";
import { InviteExternalAgentPicker } from "./registry/InviteExternalAgentPicker";

export {
  stripAt,
  registryEntriesEqual,
  type RegistryStatus,
  type RegistryEntry,
  type ScopeRequest,
} from "./registry/types";

/* ------------------------------------------------------------------ */
/*  RegistryPanel                                                       */
/* ------------------------------------------------------------------ */

export function RegistryPanel({ page = false }: { page?: boolean } = {}) {
  const [expanded, setExpanded] = useState(page);
  const { entries, isAdmin, currentUserId, loading, err, handlePatchHandle, handleAction, handleGrantRevoked } =
    useRegistry(expanded);
  // Invite / assign dialogs (Feature: invite + assign external agents to projects).
  const [inviteProjectId, setInviteProjectId] = useState<string | null>(null);
  const [invitePickerOpen, setInvitePickerOpen] = useState(false);
  const [assignEntry, setAssignEntry] = useState<RegistryEntry | null>(null);
  // Bumped whenever an invite dialog closes so the pending-invites section
  // refetches (a mint inside the dialog changes the aggregate).
  const [invitesNonce, setInvitesNonce] = useState(0);
  const [grantsEntry, setGrantsEntry] = useState<RegistryEntry | null>(null);
  const pendingCount = entries.filter((e) => e.status === "pending").length;
  // Anything not explicitly retired (revoked/rejected/suspended) is visible
  // by default so future RegistryStatus values are never silently hidden.
  const retiredEntries = entries.filter(
    (e) => e.status === "revoked" || e.status === "rejected" || e.status === "suspended",
  );
  const knownVisibleEntries = entries.filter(
    (e) => !retiredEntries.includes(e) && (e.status === "active" || e.status === "pending"),
  );
  // Catch-all for any RegistryStatus values not in the known groups above.
  const otherEntries = entries.filter(
    (e) => !retiredEntries.includes(e) && e.status !== "active" && e.status !== "pending",
  );
  const [retiredExpanded, setRetiredExpanded] = useState(false);

  return (
    <section className={page ? "" : "mt-4"} aria-label="Agent registry">
      {!page && (
      <button
        onClick={() => setExpanded((v) => !v)}
        className="flex items-center gap-2 text-xs text-shell-text-secondary hover:text-shell-text transition-colors mb-2 w-full"
        aria-expanded={expanded}
        aria-controls="agent-registry-panel"
      >
        <ChevronRight
          size={14}
          className={`transition-transform shrink-0 ${expanded ? "rotate-90" : ""}`}
          aria-hidden
        />
        <ShieldCheck size={13} aria-hidden />
        <span>Agent Registry</span>
        {entries.length > 0 && (
          <span className="text-shell-text-tertiary">({entries.length})</span>
        )}
        {pendingCount > 0 && (
          <span
            className="ml-1 px-1.5 py-0.5 rounded-full text-[10px] font-medium bg-[var(--color-shell-hue-orange)]/25 text-[var(--color-shell-hue-orange)] border border-[var(--color-shell-hue-orange)]/30"
            aria-label={`${pendingCount} pending approval`}
          >
            {pendingCount} pending
          </span>
        )}
      </button>
      )}

      <div
        id="agent-registry-panel"
        className={`space-y-2 ${expanded ? "" : "hidden"}`}
      >
        {loading ? (
          <div className="flex items-center gap-2 text-xs text-shell-text-tertiary py-2">
            <RefreshCw size={12} className="animate-spin" aria-hidden />
            Loading registry…
          </div>
        ) : err ? (
          <p className="text-xs text-[var(--color-shell-hue-red)]" role="alert">{err}</p>
        ) : entries.length === 0 ? (
          <p className="text-xs text-shell-text-tertiary py-1">
            No registered agents yet.
          </p>
        ) : (
          <>
            {/* Active + Pending: always visible */}
            {knownVisibleEntries.map((entry) => (
              <RegistryEntryRow
                key={entry.canonical_id}
                entry={entry}
                isAdmin={isAdmin}
                currentUserId={currentUserId}
                onAction={handleAction}
                onAssign={setAssignEntry}
                onGrants={setGrantsEntry}
                onPatchHandle={handlePatchHandle}
                onRevoke={handleGrantRevoked}
              />
            ))}

            {/* Other: catch-all for unknown RegistryStatus values */}
            {otherEntries.length > 0 && (
              <section className="mt-2" aria-label="Other registry entries">
                <div className="flex items-center gap-2 text-xs text-shell-text-tertiary mb-2">
                  <Archive size={12} aria-hidden />
                  Other ({otherEntries.length})
                </div>
                <div className="space-y-2">
                  {otherEntries.map((entry) => (
                    <RegistryEntryRow
                      key={entry.canonical_id}
                      entry={entry}
                      isAdmin={isAdmin}
                      currentUserId={currentUserId}
                      onAction={handleAction}
                      onAssign={setAssignEntry}
                      onGrants={setGrantsEntry}
                      onPatchHandle={handlePatchHandle}
                      onRevoke={handleGrantRevoked}
                    />
                  ))}
                </div>
              </section>
            )}

            {/* Retired: collapsed by default */}
            {retiredEntries.length > 0 && (
              <section className="mt-2" aria-label="Retired registry entries">
                <button
                  onClick={() => setRetiredExpanded((v) => !v)}
                  className="flex items-center gap-2 text-xs text-shell-text-tertiary hover:text-shell-text-secondary transition-colors mb-2"
                  aria-expanded={retiredExpanded}
                  aria-controls="retired-registry-panel"
                >
                  <ChevronRight
                    size={13}
                    className={`transition-transform shrink-0 ${retiredExpanded ? "rotate-90" : ""}`}
                    aria-hidden
                  />
                  <Archive size={12} aria-hidden />
                  Retired ({retiredEntries.length})
                </button>
                <div
                  id="retired-registry-panel"
                  className={`space-y-2 ${retiredExpanded ? "" : "hidden"}`}
                >
                  {retiredEntries.map((entry) => (
                    <RegistryEntryRow
                      key={entry.canonical_id}
                      entry={entry}
                      isAdmin={isAdmin}
                      currentUserId={currentUserId}
                      onAction={handleAction}
                      onAssign={setAssignEntry}
                      onGrants={setGrantsEntry}
                      onPatchHandle={handlePatchHandle}
                      onRevoke={handleGrantRevoked}
                    />
                  ))}
                </div>
              </section>
            )}
          </>
        )}
        <PendingAgentInvites
          active={expanded}
          refreshKey={invitesNonce}
          isAdmin={isAdmin}
        />
        <GovernanceAuditPanel isAdmin={isAdmin} />
      </div>

      {isAdmin && inviteProjectId && (
        <InviteAgentDialog
          projectId={inviteProjectId}
          onClose={() => {
            setInviteProjectId(null);
            setInvitesNonce((n) => n + 1);
          }}
        />
      )}
      {isAdmin && invitePickerOpen && (
        <InviteExternalAgentPicker
          onCancel={() => {
            setInvitePickerOpen(false);
            setInvitesNonce((n) => n + 1);
          }}
          onPick={(pid) => {
            setInvitePickerOpen(false);
            setInviteProjectId(pid);
          }}
        />
      )}
      {assignEntry && (
        <AssignAgentToProjectDialog
          entry={assignEntry}
          onClose={() => setAssignEntry(null)}
        />
      )}
      {grantsEntry && (
        <AgentGrantsPanel
          target={{
            canonical_id: grantsEntry.canonical_id,
            handle: grantsEntry.handle,
            display_name: grantsEntry.display_name,
          }}
          onClose={() => setGrantsEntry(null)}
        />
      )}
      {isAdmin && (
        <button
          type="button"
          onClick={() => setInvitePickerOpen(true)}
          className="mt-2 px-3 py-1 text-xs bg-accent text-on-accent rounded hover:bg-accent/90 transition-colors"
          aria-label="Invite external agent"
        >
          Invite external agent
        </button>
      )}
    </section>
  );
}
