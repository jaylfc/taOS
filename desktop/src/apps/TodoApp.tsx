import { useState, useEffect, useCallback } from "react";
import { ListChecks, Plus } from "lucide-react";
import { SideList, PillButton } from "@/components/look";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { MobileSplitView } from "@/components/mobile/MobileSplitView";
import { TodoListRow } from "./todo/TodoListRow";
import { CreateTodoForm } from "./todo/CreateTodoForm";
import { TodoDetailPane } from "./todo/TodoDetailPane";

export interface TodoList {
  id: string;
  owner_user_id: string;
  title: string;
  created_at: number;
  updated_at: number;
  archived_at: number | null;
}

export function TodoApp({ windowId: _windowId }: { windowId: string }) {
  const [lists, setLists] = useState<TodoList[]>([]);
  const [loading, setLoading] = useState(true);
  const [listLoadError, setListLoadError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [query, setQuery] = useState("");
  const isMobile = useIsMobile();

  const loadLists = useCallback(async () => {
    try {
      const r = await fetch("/api/todo");
      if (!r.ok) throw new Error("Could not load lists.");
      const data: unknown = await r.json();
      setLists(Array.isArray(data) ? (data as TodoList[]) : []);
      setListLoadError(null);
    } catch {
      setListLoadError("Could not load lists.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadLists();
  }, [loadLists]);

  function handleCreated(doc: TodoList) {
    setLists((prev) => [doc, ...prev]);
    setSelectedId(doc.id);
    setShowCreate(false);
  }

  const q = query.trim().toLowerCase();
  const shown = q ? lists.filter((l) => l.title.toLowerCase().includes(q)) : lists;

  const side = (
    <SideList
      title="To do"
      actionIcon={Plus}
      actionLabel="New list"
      onAction={() => setShowCreate((v) => !v)}
      query={query}
      onQueryChange={setQuery}
      searchLabel="Search to-do lists"
      searchPlaceholder="Search"
    >
      {showCreate && (
        <CreateTodoForm onCreated={handleCreated} onCancel={() => setShowCreate(false)} />
      )}
      {loading ? (
        <p className="text-sm text-shell-text/70">Loading...</p>
      ) : listLoadError ? (
        <div className="flex flex-col gap-2 px-2.5 py-3">
          <p className="text-sm text-shell-danger" role="alert">
            {listLoadError}
          </p>
          <PillButton onClick={() => void loadLists()}>Try again</PillButton>
        </div>
      ) : lists.length === 0 ? (
        <div className="flex flex-col items-start gap-2 px-2.5 py-3">
          <p className="text-sm font-semibold">No lists yet.</p>
          <p className="text-[13px] text-shell-text/70">Start with a new list.</p>
          <button
            type="button"
            onClick={() => setShowCreate(true)}
            className="text-sm text-accent transition-opacity hover:opacity-80 max-md:min-h-11 max-md:min-w-11"
          >
            Create one
          </button>
        </div>
      ) : shown.length === 0 ? (
        <p className="px-2.5 py-3 text-[13px] text-shell-text/70">No list matches.</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-0.5 p-0" aria-label="To-do lists">
          {shown.map((list) => (
            <TodoListRow
              key={list.id}
              list={list}
              selected={selectedId === list.id}
              onSelect={() => setSelectedId(list.id)}
            />
          ))}
        </ul>
      )}
    </SideList>
  );

  const detail = selectedId ? (
    <TodoDetailPane
      key={selectedId}
      listId={selectedId}
      onBack={() => setSelectedId(null)}
    />
  ) : isMobile ? null : (
    <div className="flex h-full flex-col items-center justify-center gap-2 text-center">
      <ListChecks size={32} className="text-shell-text/70" />
      <p className="text-sm text-shell-text/70">Select a list to get started.</p>
    </div>
  );

  if (isMobile) {
    return (
      <MobileSplitView
        list={side}
        detail={detail}
        selectedId={selectedId}
        onBack={() => setSelectedId(null)}
        listTitle="To do"
        hideDetailNav
      />
    );
  }

  return (
    <div className="flex h-full w-full bg-shell-bg text-shell-text">
      {side}
      <main className="min-h-0 min-w-0 flex-1 flex flex-col">
        {detail}
      </main>
    </div>
  );
}
