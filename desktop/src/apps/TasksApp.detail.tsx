import { Bot, CalendarClock, History, Pencil } from "lucide-react";
import { PillButton, Toggle, GroupCard } from "@/components/look";
import { describeSchedule, otherZone } from "./TasksApp.schedule";
import type { Task } from "./TasksApp.types";

type Props = {
  task: Task | null;
  loading: boolean;
  idle: boolean;
  /** Off on the phone, where the bar above says it. */
  showName: boolean;
  actionError: string | null;
  onToggle: (id: number, on: boolean) => void;
  onEdit: (task: Task) => void;
  onDelete: (id: number) => void;
};

export function RoutineDetail({ task, loading, idle, showName, actionError, onToggle, onEdit, onDelete }: Props) {
  if (!task) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-6 text-center">
        {loading ? (
          <p className="text-sm text-shell-text/70">Loading routines...</p>
        ) : (
          <>
            <p className="text-sm font-medium">Choose a routine</p>
            <p className="text-xs text-shell-text/70 mt-1">Select one in the list.</p>
          </>
        )}
      </div>
    );
  }

  const lastText = task.last_result?.started_at || task.last_run
    ? new Date(Number(task.last_result?.started_at || task.last_run) * 1000).toLocaleString()
    : "Never";
  const resultText = task.last_result && task.last_result.ok !== null
    ? (task.last_result.ok ? " ok" : ` failed: ${task.last_result.reason}`)
    : "";
  const scheduleText = describeSchedule(task.schedule);
  const zone = otherZone(task.schedule, task.timezone);
  const stateText = task.enabled ? "On" : "Switched off";

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto p-4">
      <div className="flex items-center gap-3">
        <span
          aria-hidden="true"
          className={`inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-full ${task.enabled ? "bg-accent text-on-accent" : "bg-shell-surface-active text-shell-text"}`}
        >
          <CalendarClock size={20} />
        </span>
        <div className="min-w-0 flex-1">
          {showName && <h2 className="m-0 text-[17px] font-bold [overflow-wrap:anywhere]">{task.name}</h2>}
          <p className={showName ? "text-sm text-shell-text/70" : "text-sm font-semibold"}>{stateText}</p>
        </div>
        <PillButton icon={Pencil} accessibleName="Edit" onClick={() => onEdit(task)} disabled={!idle}>
          Edit
        </PillButton>
      </div>

      {actionError && <div role="alert" className="mt-3 text-sm text-shell-danger">{actionError}</div>}

      <div className="mt-4">
        <GroupCard label="Routine details">
          <div className="flex w-full items-center justify-between gap-3">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">Switched on</p>
              <p className="text-xs text-shell-text/70">{task.enabled ? "Comes due on its schedule" : "Waits until you switch it on"}</p>
            </div>
            <Toggle
              label="Switched on"
              checked={task.enabled}
              onChange={(on) => onToggle(task.id, on)}
              disabled={!idle}
            />
          </div>
          <div className="flex w-full items-center gap-3">
            <CalendarClock size={16} className="shrink-0 text-shell-text/70" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">Schedule</p>
              <p className="text-xs text-shell-text/70">{scheduleText ?? task.schedule}</p>
              {scheduleText && <p className="text-xs text-shell-text/70 font-mono break-all">{task.schedule}</p>}
              {zone && <p className="text-xs text-shell-text/70">Times are in {zone}.</p>}
            </div>
          </div>
          <div className="flex w-full items-center gap-3">
            <History size={16} className="shrink-0 text-shell-text/70" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">Last time</p>
              <p className="text-xs text-shell-text/70">{lastText}{resultText}</p>
            </div>
          </div>
          <div className="flex w-full items-center gap-3">
            <Bot size={16} className="shrink-0 text-shell-text/70" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">Agent</p>
              <p className="text-xs text-shell-text/70">{task.agent_name || "None"}</p>
            </div>
          </div>
        </GroupCard>
      </div>

      <div className="mt-4">
        <GroupCard label="What it does">
          {task.description && (
            <div className="flex w-full flex-col gap-1">
              <p className="text-sm font-medium">Description</p>
              <p className="text-xs text-shell-text/70 break-words">{task.description}</p>
            </div>
          )}
          <div className="flex w-full flex-col gap-1">
            <p className="text-sm font-medium">Command</p>
            <p className="text-xs text-shell-text/70 font-mono break-all">{task.command}</p>
          </div>
        </GroupCard>
      </div>

      {task.cannot_run && (
        <div className="mt-3 text-xs text-shell-text-secondary">This routine cannot run: its command is not supported.</div>
      )}

      <div className="mt-4">
        <PillButton danger onClick={() => onDelete(task.id)} disabled={!idle}>
          Delete routine
        </PillButton>
      </div>
    </div>
  );
}
