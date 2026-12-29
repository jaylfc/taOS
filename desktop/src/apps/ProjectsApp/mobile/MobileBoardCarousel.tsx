import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { Avatar, useMenu } from "@/components/look";
import { avatarColor, hueVar } from "@/components/look/tone";
import type { CardMove } from "../board/TaskCard";

export interface BoardColumn {
  id: string;
  label: string;
}

export interface BoardTask {
  id: string;
  title: string;
  status: string;
  assignee_id?: string | null;
  claimed_by?: string | null;
  parent_task_id?: string | null;
  labels?: string[];
  priority?: number | null;
  status_note?: string;
}

export type GroupBy = "assignee" | "parent" | "label" | "priority" | null;

interface Props {
  columns: ReadonlyArray<BoardColumn>;
  tasksByColumn: Record<string, BoardTask[]>;
  groupBy: GroupBy;
  onOpenTask: (id: string) => void;
  /** What a long press on a card offers besides opening it. */
  movesFor?: (id: string) => CardMove[];
  nameOf?: (id: string) => string;
  isPerson?: (id: string) => boolean;
}

/**
 * Mobile board shell — sticky pill strip + horizontally paged columns.
 * When `groupBy` is set, each column renders collapsible swimlane sections.
 */
export function MobileBoardCarousel({ columns, tasksByColumn, groupBy, onOpenTask, movesFor, nameOf, isPerson }: Props) {
  const [activeIdx, setActiveIdx] = useState(0);
  const scrollerRef = useRef<HTMLDivElement>(null);
  const paneRefs = useRef<Array<HTMLDivElement | null>>([]);

  useEffect(() => {
    const scroller = scrollerRef.current;
    if (!scroller) return;
    const onScroll = () => {
      const w = scroller.clientWidth;
      if (w === 0) return;
      const idx = Math.round(scroller.scrollLeft / w);
      setActiveIdx(idx);
    };
    scroller.addEventListener("scroll", onScroll, { passive: true });
    return () => scroller.removeEventListener("scroll", onScroll);
  }, []);

  const goToColumn = (idx: number) => {
    paneRefs.current[idx]?.scrollIntoView({
      behavior: "smooth",
      block: "nearest",
      inline: "start",
    });
    setActiveIdx(idx);
  };

  return (
    <div className="flex h-full flex-col">
      {/* Sticky column pill strip — role=tablist */}
      <div
        role="tablist"
        aria-label="Columns"
        className="sticky top-0 z-10 flex shrink-0 gap-2 overflow-x-auto bg-shell-bg py-1 [scrollbar-width:none]"
      >
        {columns.map((c, i) => {
          const count = (tasksByColumn[c.id] ?? []).length;
          const isActive = i === activeIdx;
          return (
            <button
              key={c.id}
              role="tab"
              aria-selected={isActive}
              onClick={() => goToColumn(i)}
              className={
                "h-11 shrink-0 rounded-full px-4 text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-accent " +
                (isActive
                  ? "bg-accent text-on-accent"
                  : "bg-shell-surface-active text-shell-text")
              }
            >
              {c.label} ({count})
            </button>
          );
        })}
      </div>

      {/* Scroll-snap paged columns */}
      <div
        ref={scrollerRef}
        data-testid="mobile-board-scroller"
        className="flex flex-1 overflow-x-auto overflow-y-hidden"
        style={{ scrollSnapType: "x mandatory", WebkitOverflowScrolling: "touch" }}
      >
        {columns.map((c, i) => {
          const tasks = tasksByColumn[c.id] ?? [];
          return (
            <div
              key={c.id}
              ref={(el) => {
                paneRefs.current[i] = el;
              }}
              className="h-full w-full shrink-0 overflow-y-auto"
              style={{ scrollSnapAlign: "start" }}
            >
              {tasks.length === 0 ? (
                <EmptyColumn label={c.label} />
              ) : (
                <ColumnContent tasks={tasks} groupBy={groupBy} onOpenTask={onOpenTask} movesFor={movesFor} nameOf={nameOf} isPerson={isPerson} />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function EmptyColumn({ label }: { label: string }) {
  return (
    <div className="flex h-full items-center justify-center p-6 text-center text-sm text-shell-text/70">
      No {label.toLowerCase()} cards
    </div>
  );
}

type ItemProps = {
  onOpenTask: (id: string) => void;
  movesFor?: (id: string) => CardMove[];
  nameOf?: (id: string) => string;
  isPerson?: (id: string) => boolean;
};

function ColumnContent({ tasks, groupBy, ...item }: { tasks: BoardTask[]; groupBy: GroupBy } & ItemProps) {
  const groups = groupTasks(tasks, groupBy);
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const list = (rows: BoardTask[]) => (
    <ul className="m-0 flex list-none flex-col gap-2 py-3">
      {rows.map((t) => <TaskListItem key={t.id} task={t} {...item} />)}
    </ul>
  );

  // one group that only says "Unassigned" tells nothing
  if (groups.length === 1 && (groups[0]?.key === "_all" || groups[0]?.key === "_unassigned")) return list(tasks);

  return (
    <div className="flex flex-col">
      {groups.map((g) => {
        const isCollapsed = collapsed[g.key] ?? false;
        const Chevron = isCollapsed ? ChevronRight : ChevronDown;
        const name = groupBy === "assignee" && g.key !== "_unassigned" ? item.nameOf?.(g.key) ?? g.label : g.label;
        return (
          <section key={g.key}>
            <button
              type="button"
              aria-expanded={!isCollapsed}
              onClick={() => setCollapsed((c) => ({ ...c, [g.key]: !isCollapsed }))}
              className="sticky top-0 z-[1] flex min-h-11 w-full items-center gap-2 bg-shell-bg text-left text-[13px] font-semibold text-shell-text/70"
            >
              <Chevron aria-hidden="true" size={14} />
              <span>{name} ({g.tasks.length})</span>
            </button>
            {!isCollapsed && list(g.tasks)}
          </section>
        );
      })}
    </div>
  );
}

function TaskListItem({ task, onOpenTask, movesFor, nameOf, isPerson }: { task: BoardTask } & ItemProps) {
  const menu = useMenu(() => [
    { label: "Open", action: () => onOpenTask(task.id) },
    ...(movesFor?.(task.id) ?? []).map((m) => ({ label: m.label, action: m.run })),
  ]);
  const holder = task.claimed_by ?? task.assignee_id;
  const labels = (task.labels ?? []).filter((l) => !l.startsWith("cover:"));
  return (
    <li {...menu.bind}>
      <button
        type="button"
        data-testid="task-card"
        onClick={() => onOpenTask(task.id)}
        className="flex min-h-11 w-full items-center gap-3 rounded-2xl bg-shell-surface p-3.5 text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
      >
        <span className="min-w-0 flex-1">
          <span className="block font-semibold [overflow-wrap:anywhere]">{task.title}</span>
          {task.status_note && (
            <span className="mt-1 block text-[13px] leading-[18px] text-shell-text/70 [overflow-wrap:anywhere]" data-testid="status-line">
              {task.status_note}
            </span>
          )}
          {task.assignee_id && <span className="mt-1 block text-xs text-shell-text/70">{nameOf?.(task.assignee_id) ?? task.assignee_id}</span>}
          {labels.length > 0 && (
            <span className="mt-1.5 flex flex-wrap gap-x-3 text-xs font-semibold text-shell-text/70">
              {labels.map((l) => (
                <span key={l} className="inline-flex items-center gap-1.5">
                  <span aria-hidden="true" className="size-1.5 rounded-full" style={{ backgroundColor: hueVar(avatarColor(l)) }} />
                  {l}
                </span>
              ))}
            </span>
          )}
        </span>
        {holder && <Avatar id={holder} person={isPerson?.(holder)} size={32} />}
      </button>
      {menu.node}
    </li>
  );
}

function groupTasks(
  tasks: BoardTask[],
  groupBy: GroupBy
): Array<{ key: string; label: string; tasks: BoardTask[] }> {
  if (!groupBy) return [{ key: "_all", label: "", tasks }];
  const buckets = new Map<string, { label: string; tasks: BoardTask[] }>();
  for (const t of tasks) {
    let key: string;
    let label: string;
    switch (groupBy) {
      case "assignee":
        key = t.assignee_id ?? "_unassigned";
        label = t.assignee_id ?? "Unassigned";
        break;
      case "parent":
        key = t.parent_task_id ?? "_root";
        label = t.parent_task_id ?? "(no parent)";
        break;
      case "label":
        key = t.labels?.[0] ?? "_unlabeled";
        label = t.labels?.[0] ?? "(no label)";
        break;
      case "priority":
        key = String(t.priority ?? "_none");
        label = t.priority != null ? `P${t.priority}` : "(no priority)";
        break;
    }
    if (!buckets.has(key)) buckets.set(key, { label, tasks: [] });
    buckets.get(key)!.tasks.push(t);
  }
  return Array.from(buckets.entries()).map(([key, { label, tasks }]) => ({
    key,
    label,
    tasks,
  }));
}
