import { CalendarClock } from "lucide-react";
import { useMenu } from "@/components/look";
import type { MenuItem } from "@/components/ContextMenu";
import { describeSchedule, otherZone } from "./TasksApp.schedule";
import type { Task } from "./TasksApp.types";

type Props = {
  task: Task;
  selected: boolean;
  compact: boolean;
  onSelect: (id: number) => void;
  onToggle: (id: number) => void;
  onEdit: (task: Task) => void;
  onDelete: (id: number) => void;
};

export function RoutineRow({ task, selected, compact, onSelect, onToggle, onEdit, onDelete }: Props) {
  const menu = useMenu(() => {
    const items: MenuItem[] = [
      { label: "Open", action: () => onSelect(task.id) },
      { label: task.enabled ? "Switch off" : "Switch on", action: () => onToggle(task.id) },
      { label: "Edit", action: () => onEdit(task) },
      { label: "Delete", action: () => onDelete(task.id) },
    ];
    return items;
  });

  const lastText = task.last_result?.started_at || task.last_run
    ? new Date(Number(task.last_result?.started_at || task.last_run) * 1000).toLocaleString()
    : "Never";
  const resultText = task.last_result && task.last_result.ok !== null
    ? (task.last_result.ok ? " ok" : ` failed: ${task.last_result.reason}`)
    : "";
  const scheduleText = describeSchedule(task.schedule) ?? task.schedule;
  const zone = otherZone(task.schedule, task.timezone);
  const stateText = task.enabled ? "On" : "Switched off";

  return (
    <>
      <li className="group relative" {...menu.bind}>
        <button
          type="button"
          aria-label={task.name}
          aria-current={selected ? "true" : undefined}
          aria-describedby={`routine-${task.id}-what routine-${task.id}-last`}
          onClick={() => onSelect(task.id)}
          className="flex w-full min-w-0 items-center gap-3 rounded-[14px] px-2.5 py-2 text-left max-md:py-2.5 hover:bg-shell-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <span
            aria-hidden="true"
            className={`inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${task.enabled ? "bg-accent text-on-accent" : "bg-shell-surface-active text-shell-text/80"}`}
          >
            <CalendarClock size={18} />
          </span>
          <span className="flex min-w-0 flex-1 flex-col">
            <span className={`truncate text-sm font-semibold max-md:text-[15px] ${task.enabled ? "" : "text-shell-text/80"}`}>{task.name}</span>
            <span id={`routine-${task.id}-what`} className="truncate text-[13px] text-shell-text/70">
              {stateText} · {task.agent_name || "No agent"} · {scheduleText}{zone && ` (${zone})`}
            </span>
            <span id={`routine-${task.id}-last`} className="truncate text-[13px] text-shell-text/70">
              Last: {lastText}{resultText}
            </span>
          </span>
          {task.cannot_run && (
            <span className="shrink-0 text-xs text-shell-text-secondary">cannot run</span>
          )}
          {compact && <span aria-hidden="true" className="text-shell-text-tertiary">›</span>}
        </button>
      </li>
      {menu.node}
    </>
  );
}
