import { FIELD, HEADING } from "./look";
import { useEffect, useState } from "react";
import { Dialog } from "@/components/look";
import { projectsApi, type Project } from "@/lib/projects";
import { RegistryEntry } from "./RegistryPanel";

const SCOPE_PRESETS: { value: string; label: string; defaultOn: boolean; disabled?: boolean; hint?: string }[] = [
  { value: "project_tasks", label: "project_tasks", defaultOn: true, disabled: true, hint: "required" },
  { value: "canvas_read", label: "canvas_read", defaultOn: true },
  { value: "canvas_write", label: "canvas_write", defaultOn: true },
];

type GrantRow = { scope?: string; project_id?: string | null; expires_at?: string | null };

export function AssignAgentToProjectDialog({
  entry,
  onClose,
  onAssigned,
}: {
  entry: Pick<RegistryEntry, "canonical_id" | "handle" | "status">;
  onClose: () => void;
  onAssigned?: () => void;
}) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [projectErr, setProjectErr] = useState<string | null>(null);
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [scopes, setScopes] = useState<Record<string, boolean>>(() => {
    const init: Record<string, boolean> = {};
    for (const s of SCOPE_PRESETS) init[s.value] = s.defaultOn;
    return init;
  });
  const [isLead, setIsLead] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<string | null>(null);
  // Scopes the agent ALREADY holds on the selected project. The server treats
  // the posted `scopes` list as the agent's COMPLETE set for the project, so a
  // scope omitted here is REVOKED; anything outside the preset list is shown
  // (and kept) rather than dropped behind the operator's back (taOS #2148).
  const [heldScopes, setHeldScopes] = useState<string[]>([]);
  const [heldLoading, setHeldLoading] = useState(false);
  const [heldErr, setHeldErr] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoadingProjects(true);
    setProjectErr(null);
    projectsApi
      .list()
      .then((rows) => {
        if (!active) return;
        const list: Project[] = Array.isArray(rows) ? rows : [];
        setProjects(list);
        if (list.length > 0) setSelectedProjectId((prev) => prev || list[0]!.id);
      })
      .catch((e: unknown) => {
        if (active) setProjectErr(e instanceof Error ? e.message : "Failed to load projects");
      })
      .finally(() => {
        if (active) setLoadingProjects(false);
      });
    return () => {
      active = false;
    };
  }, []);

  // Load the agent's current grants so the dialog can show (and keep) the
  // scopes it already holds on the selected project. A failed read leaves us
  // unable to tell "no grants" from "unknown", so it blocks submission: posting
  // an incomplete list on top of a failed read is how access disappears.
  useEffect(() => {
    if (!selectedProjectId) {
      setHeldScopes([]);
      setHeldErr(null);
      setHeldLoading(false);
      return;
    }
    let active = true;
    setHeldLoading(true);
    setHeldErr(null);
    fetch(
      `/api/agents/registry/grants?canonical_id=${encodeURIComponent(entry.canonical_id)}`,
      { credentials: "include" },
    )
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data: unknown) => {
        if (!active) return;
        const rows = (data as { grants?: GrantRow[] } | null)?.grants;
        const now = Date.now();
        const held = (Array.isArray(rows) ? rows : [])
          .filter((row) => {
            if (!row?.scope || row.project_id !== selectedProjectId) return false;
            if (row.expires_at && Date.parse(row.expires_at) <= now) return false;
            return true;
          })
          .map((row) => String(row.scope));
        setHeldScopes([...new Set(held)].sort());
      })
      .catch((e: unknown) => {
        if (active) {
          setHeldScopes([]);
          setHeldErr(e instanceof Error ? e.message : "failed to load current scopes");
        }
      })
      .finally(() => {
        if (active) setHeldLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedProjectId, entry.canonical_id]);

  const presetValues = new Set(SCOPE_PRESETS.map((s) => s.value));
  const heldExtras = heldScopes.filter((s) => !presetValues.has(s));

  const buildScopes = (): string[] => {
    const out = new Set<string>();
    // Scopes the agent already holds outside the preset list are preserved.
    for (const s of heldExtras) out.add(s);
    // project_tasks is always granted regardless of its (disabled) checkbox state.
    out.add("project_tasks");
    for (const s of SCOPE_PRESETS) {
      if (s.disabled) continue;
      if (scopes[s.value]) out.add(s.value);
    }
    return [...out];
  };

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || !selectedProjectId || heldLoading || heldErr) return;
    setSubmitting(true);
    setError(null);
    try {
      const body: {
        canonical_id: string;
        scopes: string[];
        is_lead?: boolean;
      } = {
        canonical_id: entry.canonical_id,
        scopes: buildScopes(),
      };
      if (isLead) body.is_lead = true;
      const r = await fetch(`/api/projects/${selectedProjectId}/members/assign-agent`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!r.ok) {
        const err = await r.json().catch(() => ({}));
        throw new Error((err as { error?: string }).error ?? `HTTP ${r.status}`);
      }
      const project = projects.find((p) => p.id === selectedProjectId);
      const label = project?.name || project?.slug || selectedProjectId;
      setConfirmation(`Assigned ${entry.handle} to ${label}`);
      onAssigned?.();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog title={`Assign ${entry.handle} to project`} label="Assign agent to project" onClose={onClose} busy={submitting}>
      <form onSubmit={onSubmit} className="flex flex-col gap-3">
        {confirmation ? (
          <section className="space-y-3" aria-label="Assignment result">
            <p className="text-sm text-[var(--color-shell-hue-green)]">{confirmation}</p>
            <div className="flex justify-end">
              <button
                type="button"
                onClick={onClose}
                className="px-3 py-1 bg-shell-surface-active rounded hover:bg-shell-surface-active text-sm"
              >
                Done
              </button>
            </div>
          </section>
        ) : (
          <>
            <label className="block text-sm">
              <span className="text-shell-text/70">Target project</span>
              {loadingProjects ? (
                <div className="text-xs text-shell-text/70 mt-1">Loading projects…</div>
              ) : projectErr ? (
                <p role="alert" className="text-[var(--color-shell-hue-red)] text-xs mt-1">{projectErr}</p>
              ) : (
                <select
                  value={selectedProjectId}
                  onChange={(e) => setSelectedProjectId(e.target.value)}
                  className={`${FIELD} mt-1`}
                  aria-label="Target project"
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name || p.slug}
                    </option>
                  ))}
                </select>
              )}
            </label>

            <fieldset className="m-0 rounded-[20px] border-0 bg-shell-surface px-4 py-2">
              <legend className={`${HEADING} float-left w-full py-1`}>Scopes</legend>
              <div className="clear-both" />
              {SCOPE_PRESETS.map((s) => (
                <label key={s.value} className="flex min-h-11 items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="size-5 shrink-0 accent-accent"
                    checked={scopes[s.value]}
                    disabled={s.disabled}
                    onChange={(e) => setScopes((prev) => ({ ...prev, [s.value]: e.target.checked }))}
                    aria-label={`Scope ${s.label}`}
                  />
                  <span>{s.label}</span>
                  {s.disabled && s.hint && (
                    <span className="text-xs text-shell-text/70">({s.hint})</span>
                  )}
                </label>
              ))}
              <label className="mt-1 flex min-h-11 items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="size-5 shrink-0 accent-accent"
                  checked={isLead}
                  onChange={(e) => setIsLead(e.target.checked)}
                  aria-label="Make this agent the project lead"
                />
                <span>Lead</span>
              </label>
              {heldLoading && (
                <p className="text-xs text-shell-text/70 mt-1">Loading current scopes…</p>
              )}
              {heldErr && (
                <p className="text-[var(--color-shell-hue-red)] text-xs mt-1">
                  Could not load this agent&apos;s current scopes ({heldErr}); assigning is
                  disabled, because a scope it already holds and does not see here would be
                  revoked. Reopen the dialog to retry.
                </p>
              )}
              {heldExtras.map((s) => (
                <label key={s} className="flex min-h-11 items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="size-5 shrink-0 accent-accent"
                    checked
                    readOnly
                    disabled
                    aria-label={`Scope ${s}`}
                  />
                  <span>{s}</span>
                  <span className="text-xs text-shell-text/70">(current grant, kept)</span>
                </label>
              ))}
            </fieldset>

            {error && <div role="alert" className="text-[var(--color-shell-hue-red)] text-xs">{error}</div>}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={onClose}
                disabled={submitting}
                className="px-3 py-1 text-sm disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={
                  submitting || !selectedProjectId || loadingProjects || heldLoading || !!heldErr
                }
                className="px-3 py-1 bg-accent text-on-accent rounded text-sm disabled:opacity-50"
              >
                {submitting ? "Assigning…" : "Assign to project"}
              </button>
            </div>
          </>
        )}
      </form>
    </Dialog>
  );
}
