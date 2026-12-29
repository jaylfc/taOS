import { useEffect, useState } from "react";
import { projectsApi, type Project, type ProjectMember, type Routine } from "@/lib/projects";
import { RoutineForm } from "./routines/RoutineForm";
import { RoutineRow } from "./routines/RoutineRow";

// Project-scoped Routines & Schedules panel: a routine fires on a cron
// schedule, an inbound webhook, or a manual/API trigger, auto-creating a task
// on this project's board and best-effort waking the assignee agent. Kept
// inside ProjectsApp (not the global TasksApp) because routines are always
// scoped to one project's board.

export function ProjectRoutines({ project }: { project: Project }) {
  const [items, setItems] = useState<Routine[]>([]);
  const [members, setMembers] = useState<ProjectMember[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [assigneeId, setAssigneeId] = useState("");
  const [triggerKind, setTriggerKind] = useState<"cron" | "webhook" | "api">("cron");
  const [cronExpr, setCronExpr] = useState("0 3 * * *");
  const [submitting, setSubmitting] = useState(false);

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
    return () => {
      cancelled = true;
    };
  }, [project.id]);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = title.trim();
    if (!trimmed || submitting) return;
    setSubmitting(true);
    try {
      await projectsApi.routines.create(project.id, {
        title: trimmed,
        body_template: body.trim(),
        assignee_id: assigneeId || null,
        trigger_kind: triggerKind,
        cron_expr: triggerKind === "cron" ? cronExpr : null,
      });
      setTitle("");
      setBody("");
      setAssigneeId("");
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

  const remove = async (r: Routine) => {
    try {
      await projectsApi.routines.remove(project.id, r.id);
      await refresh();
    } catch (err) {
      setError(String(err));
    }
  };

  return (
    <section className="mx-auto flex w-full max-w-3xl flex-col gap-4">
      <RoutineForm
        {...{ title, setTitle, body, setBody, assigneeId, setAssigneeId, triggerKind, setTriggerKind, cronExpr, setCronExpr, submitting, members, error, create }}
      />

      {loading ? (
        <p className="text-sm text-shell-text/70">Loading routines…</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-shell-text/70">No routines for this project yet.</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Project routines">
          {items.map((r) => (
            <RoutineRow key={r.id} routine={r} onToggle={() => toggleEnabled(r)} onRun={() => runNow(r)} onDelete={() => remove(r)} />
          ))}
        </ul>
      )}
    </section>
  );
}

export default ProjectRoutines;
