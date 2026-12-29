import type { FormEvent } from "react";
import type { ProjectMember } from "@/lib/projects";

const CRON_PRESETS: { label: string; expr: string }[] = [
  { label: "Every hour", expr: "0 * * * *" },
  { label: "Daily at 3am", expr: "0 3 * * *" },
  { label: "Every 15 min", expr: "*/15 * * * *" },
];

type TriggerKind = "cron" | "webhook" | "api";

export function RoutineForm({ title, setTitle, body, setBody, assigneeId, setAssigneeId, triggerKind, setTriggerKind, cronExpr, setCronExpr, submitting, members, error, create }: {
  title: string;
  setTitle: (v: string) => void;
  body: string;
  setBody: (v: string) => void;
  assigneeId: string;
  setAssigneeId: (v: string) => void;
  triggerKind: TriggerKind;
  setTriggerKind: (v: TriggerKind) => void;
  cronExpr: string;
  setCronExpr: (v: string) => void;
  submitting: boolean;
  members: ProjectMember[];
  error: string | null;
  create: (e: FormEvent) => void;
}) {
  return (
      <form
        onSubmit={create}
        className="flex flex-col gap-2 rounded-xl border border-shell-border bg-shell-surface p-3.5"
        aria-label="Create routine"
      >
        <label className="text-sm text-shell-text-secondary">
          Title
          <input
            aria-label="Routine title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Weekly report"
            required
            className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1 text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line"
          />
        </label>
        <label className="text-sm text-shell-text-secondary">
          Task body
          <textarea
            aria-label="Routine task body"
            value={body}
            onChange={(e) => setBody(e.target.value)}
            rows={2}
            className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1 text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line"
          />
        </label>
        <div className="flex flex-wrap gap-3">
          <label className="flex-1 text-sm text-shell-text-secondary">
            Assignee
            <select
              aria-label="Assignee"
              value={assigneeId}
              onChange={(e) => setAssigneeId(e.target.value)}
              className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1 text-sm text-shell-text"
            >
              <option value="">Unassigned</option>
              {members.map((m) => (
                <option key={m.member_id} value={m.member_id}>
                  {m.member_id}
                </option>
              ))}
            </select>
          </label>
          <label className="flex-1 text-sm text-shell-text-secondary">
            Trigger
            <select
              aria-label="Trigger kind"
              value={triggerKind}
              onChange={(e) => setTriggerKind(e.target.value as "cron" | "webhook" | "api")}
              className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1 text-sm text-shell-text"
            >
              <option value="cron">Schedule (cron)</option>
              <option value="webhook">Webhook</option>
              <option value="api">API / manual only</option>
            </select>
          </label>
        </div>
        {triggerKind === "cron" && (
          <div className="flex flex-col gap-2">
            <label className="text-sm text-shell-text-secondary">
              Cron schedule
              <input
                aria-label="Cron expression"
                value={cronExpr}
                onChange={(e) => setCronExpr(e.target.value)}
                placeholder="0 3 * * *"
                required
                className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1 font-mono text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line"
              />
            </label>
            <div className="flex flex-wrap gap-2">
              {CRON_PRESETS.map((p) => (
                <button
                  key={p.expr}
                  type="button"
                  onClick={() => setCronExpr(p.expr)}
                  className="rounded-full bg-accent/10 px-2 py-0.5 text-xs font-medium text-accent hover:bg-accent/20"
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>
        )}
        {triggerKind === "webhook" && (
          <p className="text-xs text-shell-text-tertiary">
            A unique webhook URL is generated once the routine is created.
          </p>
        )}
        {error && (
          <div role="alert" className="text-xs text-red-400">
            {error}
          </div>
        )}
        <div className="flex justify-end">
          <button
            type="submit"
            disabled={submitting}
            className="rounded bg-accent/10 px-3 py-1 text-sm font-medium text-accent hover:bg-accent/20 disabled:opacity-50"
          >
            {submitting ? "Creating…" : "Create routine"}
          </button>
        </div>
      </form>
  );
}
