import { useEffect, useMemo, useState } from "react";
import type { DragEvent } from "react";
import styles from "./ProjectBoard.module.css";
import { BoardToolbar } from "./BoardToolbar";
import { BoardColumn } from "./BoardColumn";
import { BoardLane } from "./BoardLane";
import { isWaiting } from "./checkApi";
import { TaskCard } from "./TaskCard";
import { useBoardData } from "./useBoardData";
import { useBoardLive } from "./useBoardLive";
import { applyFilters } from "./boardFiltering";
import { groupByAssignee, groupByLabel, groupByParent, groupByPriority } from "./boardGrouping";
import { MOBILE_COLUMNS, MOVE_LABEL, PERSIST_KEY, VALID_GROUPS, VALID_VIEWS, columnOf, type ColStatus } from "./columns";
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
  /** When set, the board is scoped to this element and the element filter bar
   *  is hidden (the element is the active filter). Used by element drill-in. */
  elementId?: string | null;
}

export function ProjectBoard({ projectId, currentUserId, onOpenTask, onTaskEvent, isLead, elementId }: ProjectBoardProps) {
  const [viewMode, setViewMode] = useState<ViewMode>("lanes");
  const [groupBy, setGroupBy] = useState<GroupBy>("assignee");
  const [filters, setFilters] = useState<Filters>({ ...EMPTY_FILTERS, elementId: elementId ?? null });
  const [justClaimed, setJustClaimed] = useState<string | null>(null);
  const [movePopover, setMovePopover] = useState<string | null>(null);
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

  const { tasks, elements, applyEvent, setTasks, refresh } = useBoardData(projectId);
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

  const tasksByColumn = useMemo<Record<string, BoardTask[]>>(() => ({
    ready: filtered.filter((t) => t.status === "open"),
    claimed: filtered.filter((t) => columnOf(t) === "claimed"),
    check: filtered.filter(isWaiting),
    closed: filtered.filter((t) => t.status === "closed"),
    quarantined: filtered.filter((t) => t.status === "quarantined"),
    parked: filtered.filter((t) => t.status === "parked"),
  }), [filtered]);

  const lanes = useMemo(() => {
    if (viewMode !== "lanes") return null;
    const fn = { assignee: groupByAssignee, parent: groupByParent, label: groupByLabel, priority: groupByPriority }[groupBy];
    return fn(filtered);
  }, [viewMode, groupBy, filtered]);

  const counts = useMemo(() => ({
    ready: filtered.filter(t => t.status === "open").length,
    claimed: filtered.filter(t => columnOf(t) === "claimed").length,
    check: filtered.filter(isWaiting).length,
    closed: filtered.filter(t => t.status === "closed").length,
    quarantined: filtered.filter(t => t.status === "quarantined").length,
    parked: filtered.filter(t => t.status === "parked").length,
  }), [filtered]);

  const elementNameById = useMemo(
    () => Object.fromEntries(elements.map(e => [e.id, e.name])),
    [elements],
  );
  const showElementBadge = filters.elementId === null;

  const onCardDragStart = (e: DragEvent<HTMLDivElement>, task: Task) => {
    e.dataTransfer.setData("text/plain", task.id);
  };

  const dispatchDnd = useBoardMoves({ projectId, currentUserId, tasks, setTasks, viewMode, groupBy, announce: setAnnouncement });

  const renderCard = (t: Task, drag = true) => {
    const handleUnquarantine = async () => {
      if (t.status !== "quarantined" || !isLead) return;
      try {
        await projectsApi.tasks.unquarantine(projectId, t.id);
      } catch (err) {
        console.error("Unquarantine failed", err);
        if (err instanceof Error && err.message.includes("409")) {
          window.alert("This task is no longer quarantined.");
        } else {
          window.alert("Could not unquarantine task.");
        }
      }
    };
    return (
      <TaskCard
        key={t.id}
        task={t}
        onOpen={(id) => onOpenTask?.(id)}
        onMove={t.status === "quarantined" || t.status === "parked" ? undefined : (id) => setMovePopover(id)}
        justClaimed={justClaimed === t.id}
        draggable={drag && t.status !== "quarantined" && t.status !== "parked"}
        elementName={showElementBadge && t.element_id ? (elementNameById[t.element_id] ?? null) : null}
        onDragStart={drag && t.status !== "quarantined" && t.status !== "parked" ? onCardDragStart : undefined}
        isLead={isLead}
        onUnquarantine={t.status === "quarantined" && isLead ? handleUnquarantine : undefined}
      />
    );
  };

  if (isMobile) {
    return (
      <div className={styles.frame}>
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
        <MobileBoardCarousel
          columns={MOBILE_COLUMNS}
          tasksByColumn={tasksByColumn}
          groupBy={groupBy}
          onOpenTask={(id) => onOpenTask?.(id)}
        />
      </div>
    );
  }

  return (
    <div className={styles.frame}>
      <div role="status" aria-live="polite" className={styles.sr}>{announcement}</div>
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
      {viewMode === "kanban" ? (
        <div className={styles.cols}>
          {(["ready", "claimed", "check", "closed", "quarantined", "parked"] as ColStatus[]).map(s => {
            const cards = filtered.filter(t => columnOf(t) === s);
            return (
              <BoardColumn key={s} status={s} count={cards.length} onDropTask={s === "quarantined" || s === "parked" ? undefined : (id) => dispatchDnd(id, s)}>
                {cards.map(t => renderCard(t))}
              </BoardColumn>
            );
          })}
        </div>
      ) : (
        <div className={styles.lanes}>
          <div className={styles.colsHeader}>
            <span />
            <span>Ready · {counts.ready}</span>
            <span>Claimed · {counts.claimed}</span>
            <span>To check · {counts.check}</span>
            <span>Closed · {counts.closed}</span>
            <span>Quarantined · {counts.quarantined}</span>
            <span>Parked · {counts.parked}</span>
          </div>
          {lanes!.map(lane => (
            <BoardLane
              key={lane.header.key}
              header={lane.header}
              cells={{
                ready: lane.cards.filter(t => t.status === "open").map(t => renderCard(t)),
                claimed: lane.cards.filter(t => columnOf(t) === "claimed").map(t => renderCard(t)),
                check: lane.cards.filter(isWaiting).map(t => renderCard(t)),
                closed: lane.cards.filter(t => t.status === "closed").map(t => renderCard(t, false)),
                quarantined: lane.cards.filter(t => t.status === "quarantined").map(t => renderCard(t, false)),
                parked: lane.cards.filter(t => t.status === "parked").map(t => renderCard(t, false)),
              }}
              onDropTask={(id, status, laneKey) => dispatchDnd(id, status, laneKey)}
            />
          ))}
        </div>
      )}
      {movePopover && (
        <div role="dialog" aria-label="Move task" className={styles.movePop}>
          <p>Move to:</p>
          {(["ready", "claimed", "check", "closed"] as ColStatus[]).map(s => (
            <button
              key={s}
              type="button"
              onClick={() => {
                const id = movePopover;
                setMovePopover(null);
                void dispatchDnd(id, s);
              }}
            >
              {MOVE_LABEL[s] ?? s}
            </button>
          ))}
          <button type="button" onClick={() => setMovePopover(null)}>Cancel</button>
        </div>
      )}
    </div>
  );
}
