import { CheckCircle, XCircle } from "lucide-react";
import { PillButton } from "@/components/look";
import { ConsentProjectAccess } from "./ConsentProjectAccess";
import { ConsentScopeList } from "./ConsentScopeList";
import { DENY_REASON_MAX } from "./consent-model";
import { useConsentActions } from "./useConsentActions";

export function ConsentActions({
  requestId,
  scopes,
  grantedScopes,
  requestedProjectId,
  onResolved,
  source = "auth_requests",
  canonicalId,
  humanDuration,
  harness,
  denyReasonRequired = false,
  showEffectiveBinding = false,
}: {
  requestId: string;
  scopes: string[];
  /** Fewer scopes than asked for; every difference is shown. */
  grantedScopes?: string[];
  requestedProjectId?: string;
  onResolved?: () => void;
  source?: string;
  canonicalId?: string;
  humanDuration?: string;
  harness?: string;
  denyReasonRequired?: boolean;
  /** Say so when the grant is not bound to a project and counts everywhere. */
  showEffectiveBinding?: boolean;
}) {
  const c = useConsentActions({
    requestId,
    scopes,
    grantedScopes,
    requestedProjectId,
    onResolved,
    source,
    canonicalId,
    denyReasonRequired,
  });

  const pickedProjectName = c.creating
    ? c.newName.trim()
    : c.projects.find((p) => p.id === c.selectedProjectId)?.name ?? "";
  const requestedProjectName = c.resolvedRequestedProject?.name ?? "";
  const allowLabel = `Allow ${c.granted.join(", ")}${
    c.needsProject && pickedProjectName ? ` on ${pickedProjectName}` : ""
  }`;
  // Deny refuses the request as made, so it never names the picked project.
  const denyLabel = `Deny ${scopes.join(", ")}${
    c.needsProject && requestedProjectName ? ` on ${requestedProjectName}` : ""
  }`;
  const allowDisabled =
    c.busy ||
    c.projectScopes === null ||
    (scopes.length > 0 && c.granted.length === 0) ||
    (c.needsProject && (c.creating ? !c.newName.trim() : !c.selectedProjectId));

  return (
    <div className="mt-2" role="group" aria-label="Consent actions">
      {c.vocabError && (
        <p role="alert" className="mb-2 text-xs text-shell-danger">
          Could not confirm which scopes need a project ({c.vocabError}), so this
          request cannot be approved safely. Reload and try again.
        </p>
      )}
      <ConsentScopeList scopes={scopes} granted={c.granted} dropped={c.dropped} added={c.added} />
      {humanDuration && (
        <p className="mb-2 text-xs text-shell-text-secondary">{humanDuration}</p>
      )}
      {harness === "grok" && (
        <p className="mb-2 text-xs text-shell-danger">
          This token will be readable by all bots on this Grok account.
        </p>
      )}
      {showEffectiveBinding && c.projectScopes !== null && !c.needsProject && c.granted.length > 0 && (
        <p className="mb-2 text-xs font-medium text-shell-danger">
          Grants OS-wide (all projects)
        </p>
      )}
      {c.needsProject && (
        <ConsentProjectAccess
          requestId={requestId}
          requestedProjectId={requestedProjectId}
          requestedProjectNotFound={c.requestedProjectNotFound}
          resolvedRequestedProject={c.resolvedRequestedProject}
          creating={c.creating}
          selectedProjectId={c.selectedProjectId}
          projects={c.projects}
          loadingProjects={c.loadingProjects}
          busy={c.busy}
          newName={c.newName}
          canLead={c.canLead}
          makeLead={c.makeLead}
          onSelectProject={(id) => {
            c.setSelectedProjectId(id);
            c.setRequestedProjectNotFound(false);
          }}
          onStartCreate={() => {
            c.setRequestedProjectNotFound(false);
            c.setCreating(true);
          }}
          onCancelCreate={() => {
            c.setCreating(false);
            c.setNewName("");
          }}
          onNewName={c.setNewName}
          onMakeLeadChange={c.setMakeLead}
        />
      )}
      {c.leadUnconfirmed ? (
        <div className="flex flex-wrap items-center gap-2">
          <p role="alert" className="text-xs text-shell-danger">
            Approved, but the project lead could not be set. Make the agent lead from the project&apos;s Members.
          </p>
          <PillButton
            onClick={(e) => {
              e.stopPropagation();
              c.onResolved?.();
            }}
          >
            Dismiss
          </PillButton>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <PillButton
            variant="primary"
            icon={CheckCircle}
            onClick={(e) => {
              e.stopPropagation();
              void c.decide(true);
            }}
            disabled={allowDisabled}
            aria-label={allowLabel}
          >
            Allow
          </PillButton>
          <PillButton
            danger
            icon={XCircle}
            aria-label={denyLabel}
            onClick={(e) => {
              e.stopPropagation();
              if (denyReasonRequired) {
                c.setDenying(true);
                return;
              }
              void c.decide(false);
            }}
            disabled={c.busy || c.denying}
          >
            Deny
          </PillButton>
        </div>
      )}
      {c.denying && !c.leadUnconfirmed && (
        <div className="mt-2 flex flex-col gap-2">
          <textarea
            aria-label="Reason for denying"
            value={c.denyReason}
            onChange={(e) => {
              e.stopPropagation();
              c.setDenyReason(e.target.value);
            }}
            onClick={(e) => e.stopPropagation()}
            placeholder="Why is this request denied?"
            maxLength={DENY_REASON_MAX}
            rows={2}
            className="min-h-11 w-full rounded-xl border border-shell-border bg-shell-surface px-3 py-2 text-sm text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
          <div className="flex flex-wrap gap-2">
            <PillButton
              danger
              onClick={(e) => {
                e.stopPropagation();
                void c.decide(false);
              }}
              disabled={c.busy || !c.denyReason.trim()}
            >
              Confirm deny
            </PillButton>
            <PillButton
              onClick={(e) => {
                e.stopPropagation();
                c.setDenying(false);
                c.setDenyReason("");
              }}
              disabled={c.busy}
            >
              Cancel
            </PillButton>
          </div>
        </div>
      )}
      {c.error && (
        <p role="alert" className="mt-1.5 text-xs text-shell-danger">
          {c.error}
        </p>
      )}
    </div>
  );
}
