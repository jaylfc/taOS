import { PillButton, Toggle } from "@/components/look";
import type { ProjectOption } from "./consent-model";

export function ConsentProjectAccess({
  requestId,
  requestedProjectId,
  requestedProjectNotFound,
  resolvedRequestedProject,
  creating,
  selectedProjectId,
  projects,
  loadingProjects,
  busy,
  newName,
  canLead,
  makeLead,
  onSelectProject,
  onStartCreate,
  onCancelCreate,
  onNewName,
  onMakeLeadChange,
}: {
  requestId: string;
  requestedProjectId?: string;
  requestedProjectNotFound: boolean;
  resolvedRequestedProject: ProjectOption | null;
  creating: boolean;
  selectedProjectId: string;
  projects: ProjectOption[];
  loadingProjects: boolean;
  busy: boolean;
  newName: string;
  canLead: boolean;
  makeLead: boolean;
  onSelectProject: (id: string) => void;
  onStartCreate: () => void;
  onCancelCreate: () => void;
  onNewName: (name: string) => void;
  onMakeLeadChange: (checked: boolean) => void;
}) {
  return (
    <div className="mb-2">
      {requestedProjectId && requestedProjectNotFound && (
        <p role="alert" className="mb-1.5 text-xs text-shell-danger">
          Requested project {requestedProjectId} not found (not visible to you). Pick a project you can see below, or create one.
        </p>
      )}
      {requestedProjectId && resolvedRequestedProject && (
        <p className="mb-1 text-xs text-shell-text-secondary">
          Requesting access for{" "}
          <span className="font-medium text-shell-text">{resolvedRequestedProject.name}</span>{" "}
          (<code className="text-shell-text-secondary">{resolvedRequestedProject.id}</code>)
        </p>
      )}
      {!creating ? (
        <div className="flex flex-wrap items-center gap-2">
          <select
            id={`consent-project-${requestId}`}
            aria-label="Grant project access for"
            value={selectedProjectId}
            onChange={(e) => {
              e.stopPropagation();
              onSelectProject(e.target.value);
            }}
            onClick={(e) => e.stopPropagation()}
            disabled={busy || loadingProjects}
            className="min-h-11 min-w-0 flex-1 rounded-xl border border-shell-border bg-shell-surface px-3 py-2 text-sm text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
            aria-invalid={requestedProjectNotFound ? "true" : undefined}
          >
            <option value="">{loadingProjects ? "Loading..." : "Select a project"}</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
          <PillButton onClick={(e) => { e.stopPropagation(); onStartCreate(); }} disabled={busy}>
            New
          </PillButton>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <input
            aria-label="New project name"
            value={newName}
            onChange={(e) => {
              e.stopPropagation();
              onNewName(e.target.value);
            }}
            onClick={(e) => e.stopPropagation()}
            placeholder="New project name"
            className="min-h-11 min-w-0 flex-1 rounded-xl border border-shell-border bg-shell-surface px-3 py-2 text-sm text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
          <PillButton onClick={(e) => { e.stopPropagation(); onCancelCreate(); }} disabled={busy}>
            Cancel
          </PillButton>
        </div>
      )}
      {canLead && (
        <label
          className="mt-2 flex min-h-11 w-fit items-center gap-3 text-sm text-shell-text-secondary"
          onClick={(e) => e.stopPropagation()}
        >
          <Toggle label="Make project lead" checked={makeLead} onChange={onMakeLeadChange} disabled={busy} />
          Make project lead
        </label>
      )}
    </div>
  );
}
