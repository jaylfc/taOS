import { useState } from "react";
import { ListFilter } from "lucide-react";
import { Dialog, PillButton, PillTabs, SearchField } from "@/components/look";
import styles from "./BoardToolbar.module.css";
import type { ViewMode, GroupBy, Filters } from "./types";
import { BoardFilters } from "./BoardFilters";
import { ElementFilterBar } from "./ElementFilterBar";
import type { ProjectElement } from "../../../lib/projects";
import { useIsMobile } from "../../../hooks/use-is-mobile";

export interface BoardToolbarProps {
  viewMode: ViewMode;
  groupBy: GroupBy;
  filters: Filters;
  elements: ProjectElement[];
  live: boolean;
  stale?: boolean;
  onChangeView: (m: ViewMode) => void;
  onChangeGroup: (g: GroupBy) => void;
  onChangeFilters: (f: Filters) => void;
  onAddTask?: () => void;
  /** When scoped to one element the element is the filter: no bar. */
  hideElementFilter?: boolean;
}

export function BoardToolbar(p: BoardToolbarProps) {
  const isMobile = useIsMobile();
  const [sheetOpen, setSheetOpen] = useState(false);
  const search = (
    <SearchField
      label="Search cards"
      placeholder="Search cards"
      className="w-64 max-md:flex-1"
      value={p.filters.search}
      onChange={(v) => p.onChangeFilters({ ...p.filters, search: v })}
    />
  );
  const group = (
    <label className="flex items-center gap-2 text-[13px] text-shell-text/70">
      Group by
      <select aria-label="Group by" className={styles.group} value={p.groupBy} onChange={(e) => p.onChangeGroup(e.target.value as GroupBy)}>
        <option value="assignee">Person</option>
        <option value="parent">Parent card</option>
        <option value="label">Label</option>
        <option value="priority">Priority</option>
      </select>
    </label>
  );
  const elements = !p.hideElementFilter && (
    <ElementFilterBar elements={p.elements} value={p.filters.elementId} onChange={(v) => p.onChangeFilters({ ...p.filters, elementId: v })} />
  );

  if (isMobile) {
    return (
      <>
        <div className="flex items-center gap-2">
          {search}
          <PillButton icon={ListFilter} onClick={() => setSheetOpen(true)} accessibleName="Filter and group">Filter</PillButton>
        </div>
        {sheetOpen && (
          <Dialog title="Filter and group" onClose={() => setSheetOpen(false)} actions={<PillButton variant="primary" onClick={() => setSheetOpen(false)}>Done</PillButton>}>
            {group}
            <BoardFilters value={p.filters} onChange={p.onChangeFilters} open />
            {elements}
          </Dialog>
        )}
      </>
    );
  }

  return (
    <>
      <div className={styles.bar}>
        {search}
        <BoardFilters value={p.filters} onChange={p.onChangeFilters} />
        <span className={styles.grow} />
        {(p.stale || !p.live) && <span className={styles.paused} aria-label="live updates paused">Not live</span>}
        {p.viewMode === "lanes" && group}
        <PillTabs
          label="Board view"
          tabs={[{ id: "kanban", label: "Columns" }, { id: "lanes", label: p.groupBy === "assignee" ? "People" : "Lanes" }]}
          active={p.viewMode}
          onSelect={(id) => p.onChangeView(id as ViewMode)}
          className="self-center"
        />
        {p.onAddTask && <PillButton variant="primary" onClick={p.onAddTask}>New card</PillButton>}
      </div>
      {elements}
    </>
  );
}
