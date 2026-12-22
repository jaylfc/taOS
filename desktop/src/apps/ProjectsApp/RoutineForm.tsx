import { useEffect, useMemo, useState } from "react";
import type { ProjectMember, Routine } from "@/lib/projects";
import { useIsMobile } from "@/hooks/use-is-mobile";
import {
  cronPresets,
  dayOptions,
  describeCron,
  formatNextRunLocal,
  parseTimeInputValue,
  parseWeeklyCron,
  toTimeInputValue,
  weeklyCron,
} from "./cronWords";

type TriggerKind = "cron" | "webhook" | "api";

export type RoutineFormValues = {
  title: string;
  body_template: string;
  assignee_id: string | null;
  trigger_kind: TriggerKind;
  cron_expr: string | null;
};

type Props = {
  mode: "create" | "edit";
  initial?: Routine;
  members: ProjectMember[];
  memberLabel: (memberId: string) => string;
  submitting: boolean;
  onCancel?: () => void;
  onSubmit: (changes: Partial<RoutineFormValues>) => Promise<void>;
};

const PRESETS = cronPresets();

function normalizeAssignee(value: string): string | null {
  return value ? value : null;
}

export function RoutineForm({
  mode,
  initial,
  members,
  memberLabel,
  submitting,
  onCancel,
  onSubmit,
}: Props) {
  const isMobile = useIsMobile();
  const initialTrigger = (initial?.trigger_kind ?? "cron") as TriggerKind;
  const initialWeekly = parseWeeklyCron(initial?.cron_expr ?? "0 9 * * 1");
  const [title, setTitle] = useState(initial?.title ?? "");
  const [body, setBody] = useState(initial?.body_template ?? "");
  const [assigneeId, setAssigneeId] = useState(initial?.assignee_id ?? "");
  const [triggerKind, setTriggerKind] = useState<TriggerKind>(initialTrigger);
  const [cronExpr, setCronExpr] = useState(initial?.cron_expr ?? "0 9 * * 1");
  const [scheduleMode, setScheduleMode] = useState<"weekly" | "preset" | "custom">(
    initialTrigger === "cron" && initialWeekly ? "weekly" : "preset",
  );
  const [weeklyDay, setWeeklyDay] = useState(String(initialWeekly?.dayOfWeek ?? 1));
  const [weeklyTime, setWeeklyTime] = useState(
    toTimeInputValue(initialWeekly?.hour ?? 9, initialWeekly?.minute ?? 0),
  );
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    if (scheduleMode !== "weekly") return;
    const parsed = parseTimeInputValue(weeklyTime);
    if (!parsed) return;
    setCronExpr(weeklyCron(Number(weeklyDay), parsed.hour, parsed.minute));
  }, [scheduleMode, weeklyDay, weeklyTime]);

  const cronDescription = useMemo(() => describeCron(cronExpr), [cronExpr]);
  const nextRunLocal = useMemo(
    () => (mode === "edit" ? formatNextRunLocal(initial?.next_fire ?? null) : null),
    [mode, initial?.next_fire],
  );

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = title.trim();
    if (!trimmed) {
      setLocalError("Title is required.");
      return;
    }
    if ((mode === "create" ? triggerKind : initialTrigger) === "cron" && !cronExpr.trim()) {
      setLocalError("A schedule is required for a cron routine.");
      return;
    }
    if (scheduleMode === "weekly") {
      const parsed = parseTimeInputValue(weeklyTime);
      if (!parsed) {
        setLocalError("Choose a valid time.");
        return;
      }
    }

    const nextValues: RoutineFormValues = {
      title: trimmed,
      body_template: body.trim(),
      assignee_id: normalizeAssignee(assigneeId),
      trigger_kind: mode === "create" ? triggerKind : initialTrigger,
      cron_expr: (mode === "create" ? triggerKind : initialTrigger) === "cron" ? cronExpr.trim() : null,
    };

    const changes: Partial<RoutineFormValues> = {};
    if (mode === "create") {
      changes.title = nextValues.title;
      changes.body_template = nextValues.body_template;
      changes.assignee_id = nextValues.assignee_id;
      changes.trigger_kind = nextValues.trigger_kind;
      changes.cron_expr = nextValues.cron_expr;
    } else {
      if (nextValues.title !== (initial?.title ?? "")) changes.title = nextValues.title;
      if (nextValues.body_template !== (initial?.body_template ?? ""))
        changes.body_template = nextValues.body_template;
      if (nextValues.assignee_id !== (initial?.assignee_id ?? null))
        changes.assignee_id = nextValues.assignee_id;
      const initialCron = initial?.cron_expr ?? null;
      if (nextValues.cron_expr !== initialCron) changes.cron_expr = nextValues.cron_expr;
    }

    if (mode === "edit" && Object.keys(changes).length === 0) {
      setLocalError("No changes to save.");
      return;
    }

    setLocalError(null);
    await onSubmit(changes);
  };

  const heading = mode === "create" ? "Create routine" : "Edit routine";
  const submitLabel = submitting
    ? mode === "create"
      ? "Creating..."
      : "Saving..."
    : mode === "create"
      ? "Create routine"
      : "Save changes";

  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-xl border border-shell-border bg-shell-surface p-3.5"
      aria-label={heading}
    >
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-medium text-shell-text">{heading}</h3>
        {mode === "edit" && onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="text-xs text-shell-text-secondary hover:text-shell-text"
          >
            Cancel
          </button>
        )}
      </div>

      <label className="text-sm text-shell-text-secondary">
        Title
        <input
          aria-label="Routine title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="e.g. Weekly report"
          required
          className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1.5 text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line"
        />
      </label>

      <label className="text-sm text-shell-text-secondary">
        Task body
        <textarea
          aria-label="Routine task body"
          value={body}
          onChange={(e) => setBody(e.target.value)}
          rows={3}
          className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1.5 text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line"
        />
      </label>

      <div className={isMobile ? "flex flex-col gap-3" : "grid grid-cols-2 gap-3"}>
        <label className="text-sm text-shell-text-secondary">
          Assignee
          <select
            aria-label="Assignee"
            value={assigneeId}
            onChange={(e) => setAssigneeId(e.target.value)}
            className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1.5 text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line"
          >
            <option value="">Unassigned</option>
            {members.map((m) => (
              <option key={m.member_id} value={m.member_id}>
                {memberLabel(m.member_id)}
              </option>
            ))}
          </select>
        </label>

        <label className="text-sm text-shell-text-secondary">
          What starts it
          <select
            aria-label="Trigger kind"
            value={mode === "create" ? triggerKind : initialTrigger}
            onChange={(e) => setTriggerKind(e.target.value as TriggerKind)}
            disabled={mode === "edit"}
            className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1.5 text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line disabled:cursor-not-allowed disabled:opacity-70"
          >
            <option value="cron">Schedule (cron)</option>
            <option value="webhook">Webhook</option>
            <option value="api">API / manual only</option>
          </select>
        </label>
      </div>

      {mode === "edit" && (
        <p className="text-xs text-shell-text-tertiary">
          What starts this routine cannot be changed after creation.
        </p>
      )}

      {(mode === "create" ? triggerKind : initialTrigger) === "cron" && (
        <div className="flex flex-col gap-3 rounded-lg border border-shell-border bg-shell-bg-deep/40 p-3">
          <div className="flex flex-wrap gap-2" role="group" aria-label="Schedule presets">
            <button
              type="button"
              onClick={() => {
                setScheduleMode("weekly");
                const parsed = parseTimeInputValue(weeklyTime);
                if (parsed) setCronExpr(weeklyCron(Number(weeklyDay), parsed.hour, parsed.minute));
              }}
              className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                scheduleMode === "weekly"
                  ? "bg-accent/20 text-accent"
                  : "bg-shell-bg-deep text-shell-text-secondary hover:text-shell-text"
              }`}
            >
              Every week
            </button>
            {PRESETS.filter((p) => p.kind !== "weekly").map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => {
                  setScheduleMode("preset");
                  setCronExpr(p.cron);
                }}
                className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                  scheduleMode === "preset" && cronExpr === p.cron
                    ? "bg-accent/20 text-accent"
                    : "bg-shell-bg-deep text-shell-text-secondary hover:text-shell-text"
                }`}
              >
                {p.label}
              </button>
            ))}
            <button
              type="button"
              onClick={() => setScheduleMode("custom")}
              className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                scheduleMode === "custom"
                  ? "bg-accent/20 text-accent"
                  : "bg-shell-bg-deep text-shell-text-secondary hover:text-shell-text"
              }`}
            >
              Custom
            </button>
          </div>

          {scheduleMode === "weekly" && (
            <div className={isMobile ? "flex flex-col gap-3" : "grid grid-cols-2 gap-3"}>
              <label className="text-sm text-shell-text-secondary">
                Day of week
                <select
                  aria-label="Day of week"
                  value={weeklyDay}
                  onChange={(e) => setWeeklyDay(e.target.value)}
                  className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1.5 text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line"
                >
                  {dayOptions().map((d) => (
                    <option key={d.value} value={String(d.value)}>
                      {d.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-sm text-shell-text-secondary">
                Time
                <input
                  aria-label="Time"
                  type="time"
                  value={weeklyTime}
                  onChange={(e) => setWeeklyTime(e.target.value)}
                  className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1.5 text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line"
                />
              </label>
            </div>
          )}

          {scheduleMode === "custom" && (
            <label className="text-sm text-shell-text-secondary">
              Cron expression
              <input
                aria-label="Cron expression"
                value={cronExpr}
                onChange={(e) => setCronExpr(e.target.value)}
                placeholder="0 9 * * 1"
                className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1.5 font-mono text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line"
              />
            </label>
          )}

          {scheduleMode === "preset" && (
            <label className="text-sm text-shell-text-secondary">
              Cron expression
              <input
                aria-label="Cron expression"
                value={cronExpr}
                onChange={(e) => {
                  setCronExpr(e.target.value);
                  setScheduleMode("custom");
                }}
                className="mt-1 w-full rounded bg-shell-bg-deep px-2 py-1.5 font-mono text-sm text-shell-text outline-none focus:ring-2 focus:ring-accent-line"
              />
            </label>
          )}

          <div className="text-xs text-shell-text-tertiary" aria-live="polite">
            <p>
              Schedule: <span className="text-shell-text-secondary">{cronDescription}</span>
            </p>
            {mode === "edit" && (
              <p className="mt-1">
                Next run (your time):{" "}
                <span className="text-shell-text-secondary">{nextRunLocal}</span>
              </p>
            )}
          </div>
        </div>
      )}

      {(mode === "create" ? triggerKind : initialTrigger) === "webhook" && (
        <p className="text-xs text-shell-text-tertiary">
          A unique webhook URL is generated when the routine is created.
        </p>
      )}

      {localError && (
        <div role="alert" className="text-xs text-red-400">
          {localError}
        </div>
      )}

      <div className="flex justify-end gap-2">
        {mode === "edit" && onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="rounded px-3 py-1.5 text-sm text-shell-text-secondary hover:text-shell-text"
          >
            Cancel
          </button>
        )}
        <button
          type="submit"
          disabled={submitting}
          className="rounded bg-accent/10 px-3 py-1.5 text-sm font-medium text-accent hover:bg-accent/20 disabled:opacity-50"
        >
          {submitLabel}
        </button>
      </div>
    </form>
  );
}
