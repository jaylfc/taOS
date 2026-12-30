import { Plus } from "lucide-react";
import { SideList, PillButton } from "@/components/look";
import { RoutineRow } from "./TasksApp.row";
import type { Task } from "./TasksApp.types";

type Props = {
  tasks: Task[];
  shown: Task[];
  query: string;
  onQueryChange: (q: string) => void;
  loading: boolean;
  error: string | null;
  actionError?: string | null;
  actionNotice?: string | null;
  setLoading: (v: boolean) => void;
  fetchTasks: () => void;
  compact: boolean;
  isMobile: boolean;
  selectedId: number | null;
  onSelect: (id: number) => void;
  onToggle: (id: number) => void;
  onEdit: (task: Task) => void;
  onDelete: (id: number) => void;
  onAdd: () => void;
};

export function TasksAppList({
  tasks, shown, query, onQueryChange, loading, error, actionError, actionNotice, setLoading, fetchTasks,
  compact, isMobile, selectedId, onSelect, onToggle, onEdit, onDelete, onAdd,
}: Props) {
  return (
    <SideList
      title="Routines"
      actionIcon={Plus}
      actionLabel="Add routine"
      onAction={onAdd}
      query={query}
      onQueryChange={onQueryChange}
      searchLabel="Search routines"
      searchPlaceholder="Search"
    >
      {actionError && (
        <div role="alert" className="px-2.5 py-2 text-xs text-shell-danger">{actionError}</div>
      )}
      {actionNotice && (
        <div role="status" className="px-2.5 py-2 text-xs text-shell-text/70">{actionNotice}</div>
      )}
      {loading && tasks.length === 0 ? (
        <div aria-busy="true" aria-label="Loading routines" className="flex flex-col gap-2 pt-2">
          <span className="sr-only">Loading routines...</span>
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-16 rounded-[14px] bg-shell-surface animate-pulse" />
          ))}
        </div>
      ) : error && tasks.length === 0 ? (
        <div className="flex flex-col items-start gap-2 px-2.5 py-3">
          <div role="alert" className="text-sm text-shell-danger">{error}</div>
          <PillButton onClick={() => { setLoading(true); fetchTasks(); }}>Try again</PillButton>
        </div>
      ) : shown.length === 0 ? (
        <div className="flex flex-col items-start gap-2 px-2.5 py-3">
          {tasks.length === 0 ? (
            <>
              <p className="text-sm font-semibold">No routine yet</p>
              <p className="text-[13px] text-shell-text/70">Start from a preset or write your own.</p>
              <PillButton variant="primary" onClick={onAdd}>New routine</PillButton>
            </>
          ) : (
            <p className="text-[13px] text-shell-text/70">No routine matches.</p>
          )}
        </div>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-0.5 p-0" aria-label="Routines">
          {shown.map((t) => (
            <RoutineRow
              key={t.id}
              task={t}
              selected={!isMobile && selectedId === t.id}
              compact={compact}
              onSelect={onSelect}
              onToggle={onToggle}
              onEdit={onEdit}
              onDelete={onDelete}
            />
          ))}
        </ul>
      )}
      {error && tasks.length > 0 && (
        <div className="px-2.5 py-2">
          <div role="alert" className="text-xs text-shell-text/70">This list may be old. {error}</div>
          <PillButton onClick={() => fetchTasks()}>Try again</PillButton>
        </div>
      )}
    </SideList>
  );
}
