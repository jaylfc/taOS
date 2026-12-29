import type { FormEvent } from "react";
import type { ProjectMember } from "@/lib/projects";
import { CARD, CHIP, FIELD, LABEL } from "../shell/form";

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
        className={`${CARD} flex flex-col gap-3`}
        aria-label="Create routine"
      >
        <label className={LABEL}>
          Title
          <input
            aria-label="Routine title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Weekly report"
            required
            className={FIELD}
          />
        </label>
        <label className={LABEL}>
          Task body
          <textarea
            aria-label="Routine task body"
            value={body}
            onChange={(e) => setBody(e.target.value)}
            rows={2}
            className={FIELD}
          />
        </label>
        <div className="flex flex-wrap gap-3">
          <label className={`${LABEL} flex-1`}>
            Assignee
            <select
              aria-label="Assignee"
              value={assigneeId}
              onChange={(e) => setAssigneeId(e.target.value)}
              className={FIELD}
            >
              <option value="">Unassigned</option>
              {members.map((m) => (
                <option key={m.member_id} value={m.member_id}>
                  {m.member_id}
                </option>
              ))}
            </select>
          </label>
          <label className={`${LABEL} flex-1`}>
            Trigger
            <select
              aria-label="Trigger kind"
              value={triggerKind}
              onChange={(e) => setTriggerKind(e.target.value as "cron" | "webhook" | "api")}
              className={FIELD}
            >
              <option value="cron">Schedule (cron)</option>
              <option value="webhook">Webhook</option>
              <option value="api">API / manual only</option>
            </select>
          </label>
        </div>
        {triggerKind === "cron" && (
          <div className="flex flex-col gap-2">
            <label className={LABEL}>
              Cron schedule
              <input
                aria-label="Cron expression"
                value={cronExpr}
                onChange={(e) => setCronExpr(e.target.value)}
                placeholder="0 3 * * *"
                required
                className={`${FIELD} font-mono`}
              />
            </label>
            <div className="flex flex-wrap gap-2">
              {CRON_PRESETS.map((p) => (
                <button
                  key={p.expr}
                  type="button"
                  onClick={() => setCronExpr(p.expr)}
                  className={`${CHIP} bg-shell-surface-active`}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>
        )}
        {triggerKind === "webhook" && (
          <p className="text-xs text-shell-text/70">
            A unique webhook URL is generated once the routine is created.
          </p>
        )}
        {error && (
          <div role="alert" className="text-xs text-shell-danger">
            {error}
          </div>
        )}
        <div className="flex justify-end">
          <button
            type="submit"
            disabled={submitting}
            className="min-h-9 rounded-full bg-accent px-5 text-[13px] font-semibold text-on-accent disabled:opacity-45 max-md:min-h-11"
          >
            {submitting ? "Creating…" : "Create routine"}
          </button>
        </div>
      </form>
  );
}
