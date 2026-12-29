import { useEffect, useMemo, useState } from "react";
import type { DragEvent, ReactNode } from "react";
import styles from "./ProjectBoard.module.css";
import { BoardToolbar } from "./BoardToolbar";
import { BoardColumn } from "./BoardColumn";
import { BoardLane } from "./BoardLane";
import { TaskCard } from "./TaskCard";
import { useBoardData } from "./useBoardData";
import { useBoardLive } from "./useBoardLive";
import { applyFilters } from "./boardFiltering";
import { groupByAssignee, groupByLabel, groupByParent, groupByPriority } from "./boardGrouping";
import { COLUMN_NAME, MOVE_TARGETS, PERSIST_KEY, VALID_GROUPS, VALID_VIEWS, columnOf, shownColumns, type ColStatus } from "./columns";
import { dndAction } from "./boardDnd";
import { PillButton } from "@/components/look";
import { useBoardMoves } from "./use-board-moves";
import { EMPTY_FILTERS } from "./types";
import type { Filters, GroupBy, Task, ViewMode } from "./types";
import { projectsApi } from "../../../lib/projects";
import { useIsMobile } from "../../../hooks/use-is-mobile";
import { MobileBoardCarousel } from "../mobile/MobileBoardCarousel";
import type { BoardTask } from "../mobile/MobileBoardCarousel";

export interface ProjectBoardProps {
  projectId: string;
  currentUserId: string;
  onOpenTask?: (id: string) => void;
  /** Called on every live task change. The board holds the only live connection. */
  onTaskEvent?: () => void;
  isLead?: boolean;
  /** A holder's name for an agent or person id. */
  nameOf?: (id: string) => string;
  openTaskId?: string | null;
  isPerson?: (id: string) => boolean;
  /** When set, the board is scoped to this element and the element filter bar
   *  is hidden (the element is the active filter). Used by element drill-in. */
  elementId?: string | null;
}

export function ProjectBoard({ projectId, currentUserId, onOpenTask, onTaskEvent, isLead, elementId, nameOf, openTaskId, isPerson }: ProjectBoardProps) {
  const [viewMode, setViewMode] = useState<ViewMode>("kanban");
  const [groupBy, setGroupBy] = useState<GroupBy>("assignee");
  const [filters, setFilters] = useState<Filters>({ ...EMPTY_FILTERS, elementId: elementId ?? null });
  const [justClaimed, setJustClaimed] = useState<string | null>(null);
  const [problem, setProblem] = useState<{ project: string; text: string } | null>(null);
  const [announcement, setAnnouncement] = useState("");

  // Keep the board scoped to the drilled-in element when the prop changes.
  useEffect(() => {
    setFilters((f) => (f.elementId === (elementId ?? null) ? f : { ...f, elementId: elementId ?? null }));
  }, [elementId]);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(PERSIST_KEY(projectId));
      if (raw) {
        const p = JSON.parse(raw) as { viewMode?: string; groupBy?: string };
        if (p.viewMode && VALID_VIEWS.includes(p.viewMode as ViewMode)) setViewMode(p.viewMode as ViewMode);
        if (p.groupBy && VALID_GROUPS.includes(p.groupBy as GroupBy)) setGroupBy(p.groupBy as GroupBy);
      }
    } catch { /* ignore */ }
  }, [projectId]);

  useEffect(() => {
    localStorage.setItem(PERSIST_KEY(projectId), JSON.stringify({ viewMode, groupBy }));
  }, [projectId, viewMode, groupBy]);

  const { tasks, elements, loading, failed, applyEvent, refresh } = useBoardData(projectId);
  const { connected } = useBoardLive(projectId, (e) => {
    if (e.kind === "task.claimed") {
      const id = String((e.payload as { id?: string }).id ?? "");
      if (id) {
        setJustClaimed(id);
        setTimeout(() => setJustClaimed(null), 1500);
      }
    }
    applyEvent(e);
    if (e.kind.startsWith("task.")) {
      void refresh();
      onTaskEvent?.();
    }
  });

  const filtered = useMemo(() => applyFilters(tasks, filters), [tasks, filters]);

  const isMobile = useIsMobile();

  const count = (col: ColStatus) => filtered.filter((t) => columnOf(t) === col).length;
  const columns = shownColumns(count);

  const tasksByColumn: Record<string, BoardTask[]> = Object.fromEntries(
    columns.map((col) => [col, filtered.filter((t) => columnOf(t) === col)]),
  );

  const lanes = useMemo(() => {
    if (viewMode !== "lanes") return null;
    const fn = { assignee: groupByAssignee, parent: groupByParent, label: groupByLabel, priority: groupByPriority }[groupBy];
    return fn(filtered);
  }, [viewMode, groupBy, filtered]);

  const elementNameById = useMemo(
    () => Object.fromEntries(elements.map(e => [e.id, e.name])),
    [elements],
  );
  const showElementBadge = filters.elementId === null;

  const onCardDragStart = (e: DragEvent<HTMLDivElement>, task: Task) => {
    e.dataTransfer.setData("text/plain", task.id);
  };

  const dispatchDnd = useBoardMoves({
    projectId, currentUserId, tasks, refresh, viewMode, groupBy, announce: setAnnouncement,
    fail: (text) => setProblem(text ? { project: projectId, text } : null),
  });

  // the same rule as dragging: only what the board would accept is offered
  const movesFor = (t: Task) =>
    t.status === "quarantined" || t.status === "parked" ? [] : MOVE_TARGETS.filter((col) => {
      const result = dndAction({ task: t, target: { columnStatus: col }, viewMode: "kanban", currentUserId });
      return !("blocked" in result) && result.calls.length > 0;
    }).map((col) => ({ label: `Move to ${COLUMN_NAME[col]}`, run: () => void dispatchDnd(t.id, col) }));

  const unquarantine = async (t: Task) => {
    if (t.status !== "quarantined" || !isLead) return;
    setProblem(null);
    try {
      await projectsApi.tasks.unquarantine(projectId, t.id);
      refresh();
    } catch (err) {
      console.error("Unquarantine failed", err);
      const gone = err instanceof Error && err.message.includes("409");
      setProblem({ project: projectId, text: gone ? "This task is no longer quarantined." : "Could not unquarantine task." });
      if (gone) refresh();
    }
  };

  const renderCard = (t: Task, drag = true) => {
    const movable = drag && t.status !== "quarantined" && t.status !== "parked";
    return (
      <TaskCard
        key={t.id}
        task={t}
        onOpen={(id) => onOpenTask?.(id)}
        moves={movesFor(t)}
        holderName={t.claimed_by ? (t.claimed_by === currentUserId ? "You" : nameOf?.(t.claimed_by) ?? t.claimed_by) : null}
        person={!!t.claimed_by && (t.claimed_by === currentUserId || !!isPerson?.(t.claimed_by))}
        selected={openTaskId === t.id}
        justClaimed={justClaimed === t.id}
        draggable={movable}
        elementName={showElementBadge && t.element_id ? (elementNameById[t.element_id] ?? null) : null}
        onDragStart={movable ? onCardDragStart : undefined}
        isLead={isLead}
        onUnquarantine={t.status === "quarantined" && isLead ? () => void unquarantine(t) : undefined}
      />
    );
  };

  const toolbar = (
    <BoardToolbar
      viewMode={viewMode}
      groupBy={groupBy}
      filters={filters}
      elements={elements}
      live={connected}
      onChangeView={setViewMode}
      onChangeGroup={setGroupBy}
      onChangeFilters={setFilters}
      hideElementFilter={elementId != null}
    />
  );
  const notices = (
    <>
      {problem?.project === projectId && (
        <div role="alert" className="flex flex-wrap items-center gap-3 py-2 text-sm text-shell-danger">
          {problem.text}
          <PillButton onClick={() => setProblem(null)}>Dismiss</PillButton>
        </div>
      )}
      {failed && (
        <div role="alert" className="flex flex-wrap items-center gap-3 py-2 text-sm text-shell-danger">
          The cards could not be loaded.
          <PillButton onClick={refresh}>Try again</PillButton>
        </div>
      )}
      {loading && tasks.length === 0 && <p className="m-0 py-2 text-sm text-shell-text/70">Loading cards...</p>}
    </>
  );

  if (isMobile) {
    return (
      <div className={styles.frame}>
        {toolbar}
        {notices}
        <MobileBoardCarousel
          columns={columns.map((col) => ({ id: col, label: COLUMN_NAME[col] }))}
          tasksByColumn={tasksByColumn}
          groupBy={groupBy}
          onOpenTask={(id) => onOpenTask?.(id)}
          movesFor={(id) => { const t = tasks.find((x) => x.id === id); return t ? movesFor(t) : []; }}
          nameOf={nameOf}
          isPerson={(id) => id === currentUserId || !!isPerson?.(id)}
        />
      </div>
    );
  }

  return (
    <div className={styles.frame}>
      <div role="status" aria-live="polite" className={styles.sr}>{announcement}</div>
      {toolbar}
      {notices}
      {viewMode === "kanban" ? (
        <div className={styles.cols}>
          {columns.map((col) => (
            <BoardColumn key={col} status={col} count={count(col)} onDropTask={col === "quarantined" || col === "parked" ? undefined : (id) => dispatchDnd(id, col)}>
              {filtered.filter((t) => columnOf(t) === col).map((t) => renderCard(t))}
            </BoardColumn>
          ))}
        </div>
      ) : (
        <div className={styles.lanes}>
          <div className={styles.colsHeader} style={{ gridTemplateColumns: `180px repeat(${columns.length}, minmax(200px, 1fr))` }}>
            <span />
            {columns.map((col) => <span key={col}>{COLUMN_NAME[col]} · {count(col)}</span>)}
          </div>
          {lanes!.map((lane) => (
            <BoardLane
              key={lane.header.key}
              header={groupBy === "assignee" && lane.header.key !== "__unassigned__" ? { ...lane.header, title: nameOf?.(lane.header.key) ?? lane.header.title } : lane.header}
              columns={columns}
              cells={Object.fromEntries(columns.map((col) => [col, lane.cards.filter((t) => columnOf(t) === col).map((t) => renderCard(t, col !== "closed"))])) as unknown as Record<ColStatus, ReactNode>}
              onDropTask={(id, status, laneKey) => dispatchDnd(id, status, laneKey)}
            />
          ))}
        </div>
      )}
    </div>
  );
}
