import { useEffect, useMemo, useState } from "react";
import { projectsApi, type Project, type ProjectMember, type Routine } from "@/lib/projects";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { RoutineForm, type RoutineFormValues } from "./RoutineForm";
import { describeCron, formatLastFired, formatNextRunLocal } from "./cronWords";

// Project-scoped Routines & Schedules panel: a routine fires on a cron
// schedule, an inbound webhook, or a manual/API trigger, auto-creating a task
// on this project's board and best-effort waking the assignee agent. Kept
// inside ProjectsApp (not the global TasksApp) because routines are always
// scoped to one project's board.

type AgentSummary = { id: string; name: string; display_name?: string };
type RegistryEntry = { handle?: string; canonical_id?: string; display_name?: string };

function memberDisplayName(
  memberId: string,
  byAgentId: Map<string, AgentSummary>,
  byRegistryId: Map<string, RegistryEntry>,
): string {
  const agent = byAgentId.get(memberId);
  if (agent) return agent.display_name || agent.name || memberId;
  const reg = byRegistryId.get(memberId);
  if (reg) return reg.display_name || reg.handle || memberId;
  return memberId;
}

export function ProjectRoutines({ project }: { project: Project }) {
  const [items, setItems] = useState<Routine[]>([]);
  const [members, setMembers] = useState<ProjectMember[]>([]);
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [registry, setRegistry] = useState<RegistryEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Routine | null>(null);

  const refresh = () =>
    projectsApi.routines
      .list(project.id)
      .then(setItems)
      .catch(() => setError("Could not load routines for this project."));

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    projectsApi.routines
      .list(project.id)
      .then((rows) => {
        if (!cancelled) setItems(rows);
      })
      .catch(() => {
        if (!cancelled) setError("Could not load routines for this project.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    projectsApi.members
      .list(project.id)
      .then((rows) => {
        if (!cancelled) setMembers(rows);
      })
      .catch(() => {
        if (!cancelled) setMembers([]);
      });
    fetch("/api/agents")
      .then((r) => (r.ok ? r.json() : []))
      .then((rows) => {
        if (!cancelled && Array.isArray(rows)) setAgents(rows as AgentSummary[]);
      })
      .catch(() => {});
    fetch("/api/agents/registry")
      .then((r) => (r.ok ? r.json() : []))
      .then((rows) => {
        if (!cancelled && Array.isArray(rows)) setRegistry(rows as RegistryEntry[]);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [project.id]);

  const memberLabel = useMemo(() => {
    const byAgentId = new Map<string, AgentSummary>();
    for (const a of agents) byAgentId.set(a.id, a);
    const byRegistryId = new Map<string, RegistryEntry>();
    for (const r of registry) {
      if (r.canonical_id) byRegistryId.set(r.canonical_id, r);
      if (r.handle) byRegistryId.set(r.handle, r);
    }
    return (memberId: string) => memberDisplayName(memberId, byAgentId, byRegistryId);
  }, [agents, registry]);

  const create = async (changes: Partial<RoutineFormValues>) => {
    setSubmitting(true);
    try {
      await projectsApi.routines.create(project.id, {
        title: changes.title ?? "",
        body_template: changes.body_template ?? "",
        assignee_id: changes.assignee_id ?? null,
        trigger_kind: (changes.trigger_kind ?? "cron") as "cron" | "webhook" | "api",
        cron_expr: changes.trigger_kind === "cron" ? (changes.cron_expr ?? null) : null,
      });
      setError(null);
      await refresh();
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const saveEdit = async (routine: Routine, changes: Partial<RoutineFormValues>) => {
    setSubmitting(true);
    try {
      await projectsApi.routines.update(project.id, routine.id, changes);
      setEditingId(null);
      setError(null);
      await refresh();
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const toggleEnabled = async (r: Routine) => {
    try {
      await projectsApi.routines.update(project.id, r.id, { enabled: !r.enabled });
      await refresh();
    } catch (err) {
      setError(String(err));
    }
  };

  const runNow = async (r: Routine) => {
    try {
      await projectsApi.routines.trigger(project.id, r.id);
      await refresh();
    } catch (err) {
      setError(String(err));
    }
  };

  const confirmDelete = async () => {
    if (!pendingDelete) return;
    const target = pendingDelete;
    setPendingDelete(null);
    try {
      await projectsApi.routines.remove(project.id, target.id);
      if (editingId === target.id) setEditingId(null);
      await refresh();
    } catch (err) {
      setError(String(err));
    }
  };

  const editingRoutine = editingId ? items.find((r) => r.id === editingId) ?? null : null;

  return (
    <section className="flex flex-col gap-4">
      {!editingRoutine && (
        <RoutineForm
          mode="create"
          members={members}
          memberLabel={memberLabel}
          submitting={submitting && !editingId}
          onSubmit={create}
        />
      )}

      {error && (
        <div role="alert" className="text-xs text-red-400">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-shell-text-tertiary">Loading routines...</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-shell-text-secondary">No routines for this project yet.</p>
      ) : (
        <ul className="flex flex-col gap-2" aria-label="Project routines">
          {items.map((r) => {
            const webhookUrl =
              r.trigger_kind === "webhook" && r.webhook_token
                ? `${window.location.origin}/api/webhooks/routines/${r.webhook_token}`
                : null;
            const isEditing = editingId === r.id;
            return (
              <li
                key={r.id}
                className="flex flex-col gap-2 rounded-xl border border-shell-border bg-shell-surface p-3.5"
              >
                {isEditing && editingRoutine ? (
                  <RoutineForm
                    mode="edit"
                    initial={editingRoutine}
                    members={members}
                    memberLabel={memberLabel}
                    submitting={submitting}
                    onCancel={() => setEditingId(null)}
                    onSubmit={(changes) => saveEdit(r, changes)}
                  />
                ) : (
                  <>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center rounded-full bg-accent/10 px-2 py-0.5 text-xs font-medium capitalize text-accent">
                        {r.trigger_kind}
                      </span>
                      <p className="text-sm font-medium text-shell-text">{r.title}</p>
                      <label className="ml-auto flex items-center gap-1.5 text-xs text-shell-text-secondary">
                        <input
                          type="checkbox"
                          checked={!!r.enabled}
                          onChange={() => toggleEnabled(r)}
                          aria-label={`Toggle enabled for ${r.title}`}
                        />
                        Enabled
                      </label>
                    </div>

                    {r.trigger_kind === "cron" && (
                      <div className="text-xs text-shell-text-tertiary">
                        <p>
                          Schedule:{" "}
                          <span className="text-shell-text-secondary">
                            {describeCron(r.cron_expr)}
                          </span>
                        </p>
                        <p className="mt-0.5">
                          Last ran: {formatLastFired(r.last_fired)}. Next run (your time):{" "}
                          <span className="text-shell-text-secondary">
                            {formatNextRunLocal(r.next_fire)}
                          </span>
                        </p>
                      </div>
                    )}

                    {webhookUrl && (
                      <p className="truncate text-xs text-shell-text-tertiary" title={webhookUrl}>
                        Webhook URL: {webhookUrl}
                      </p>
                    )}

                    {r.assignee_id && (
                      <p className="text-xs text-shell-text-tertiary">
                        Assignee: {memberLabel(r.assignee_id)}
                      </p>
                    )}

                    <div className="flex flex-wrap justify-end gap-3 text-xs">
                      <button
                        type="button"
                        onClick={() => setEditingId(r.id)}
                        className="text-shell-text-secondary hover:text-shell-text"
                        aria-label={`Edit ${r.title}`}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => runNow(r)}
                        className="text-accent hover:underline"
                      >
                        Run now
                      </button>
                      <button
                        type="button"
                        onClick={() => setPendingDelete(r)}
                        className="text-red-400 hover:underline"
                        aria-label={`Delete ${r.title}`}
                      >
                        Delete
                      </button>
                    </div>
                  </>
                )}
              </li>
            );
          })}
        </ul>
      )}

      <ConfirmDialog
        open={pendingDelete !== null}
        title="Delete routine"
        message={
          pendingDelete
            ? `Delete "${pendingDelete.title}"? This cannot be undone.`
            : undefined
        }
        confirmLabel="Delete"
        cancelLabel="Cancel"
        danger
        onConfirm={() => {
          void confirmDelete();
        }}
        onCancel={() => setPendingDelete(null)}
      />
    </section>
  );
}

export default ProjectRoutines;
