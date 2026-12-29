import { useEffect, useState, useRef, useCallback } from "react";
import { projectsApi, type Project, type ProjectList, type ProjectListEntry } from "@/lib/projects";

const EMPTY_LIST: ProjectList = { id: "", project_id: "", title: "", description: "", status: "active", created_by: "", created_at: 0, updated_at: 0 };

export function useLists(project: Project) {
  const [lists, setLists] = useState<ProjectList[]>([]);
  const [selectedListId, setSelectedListId] = useState<string | null>(null);
  const [entries, setEntries] = useState<ProjectListEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [quickText, setQuickText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [createDialogOpen, setCreateDialogOpen] = useState(false);
  const [deleteConfirmId, setDeleteConfirmId] = useState<string | null>(null);
  const [removeConfirmEntry, setRemoveConfirmEntry] = useState<{ listId: string; entryId: string } | null>(null);
  const [showOriginalId, setShowOriginalId] = useState<string | null>(null);
  const quickInputRef = useRef<HTMLInputElement>(null);
  // Current selection, readable from inside an async closure that captured an
  // older one. Assigned during render so it is correct before any effect runs.
  const selectedListIdRef = useRef<string | null>(selectedListId);
  selectedListIdRef.current = selectedListId;

  // Drop the previous project's selection DURING RENDER, not in an effect.
  // ProjectWorkspace renders <ProjectLists project={project} /> unkeyed and is
  // itself unkeyed, so a project switch reuses this component. Resetting in an
  // effect is too late: the entries effect re-runs in the same commit (its deps
  // include project.id) and would fetch
  // /api/projects/<new>/lists/<old-list-id>/entries first. This is React's
  // adjust-state-on-prop-change pattern and it runs before any effect.
  const [prevProjectId, setPrevProjectId] = useState(project.id);
  if (prevProjectId !== project.id) {
    setPrevProjectId(project.id);
    setSelectedListId(null);
    setEntries([]);
  }

  const refreshLists = useCallback(() => {
    // Sets state, like refreshEntries below. It used to only RETURN the lists,
    // so createList/deleteList awaited a fetch whose result was discarded -- a
    // created list never appeared in the rail and a deleted one never left it,
    // because the mount effect was the only caller of setLists.
    return projectsApi.lists.list(project.id)
      .then((ls) => {
        setLists(ls);
        return ls;
      })
      .catch(() => {
        setError("Could not load lists.");
        return [] as ProjectList[];
      });
  }, [project.id]);

  const refreshEntries = useCallback(() => {
    if (!selectedListId) return Promise.resolve([] as ProjectListEntry[]);
    const forListId = selectedListId;
    return projectsApi.lists.entries.list(project.id, forListId)
      .then((ents) => {
        // Drop a response whose list is no longer selected. Two quick clicks
        // race, and the slower fetch used to land last and show one list's
        // entries under another's heading. The ref is the CURRENT selection;
        // this closure's own copy is stale by definition.
        if (forListId !== selectedListIdRef.current) return ents;
        setEntries(ents);
        return ents;
      })
      .catch(() => {
        setError("Could not load entries.");
        return [] as ProjectListEntry[];
      });
  }, [project.id, selectedListId]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    refreshLists()
      .then((ls) => {
        if (!cancelled) {
          setLists(ls);
          // Keep the selection only if it belongs to THIS project's lists.
          // ProjectWorkspace renders <ProjectLists project={project} /> with no
          // key and is itself unkeyed, so switching project does not remount:
          // the previous project's selectedListId survived and the entries
          // effect then fetched /api/projects/<new>/lists/<old-id>/entries.
          // The functional form also avoids depending on a stale closure value.
          setSelectedListId((prev) =>
            prev && ls.some((l) => l.id === prev) ? prev : (ls[0]?.id ?? null));
        }
      })
      .catch(() => {
        if (!cancelled) setError("Could not load lists for this project.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [project.id, refreshLists]);

  useEffect(() => {
    if (!selectedListId) { setEntries([]); return; }
    let cancelled = false;
    setLoading(true);
    refreshEntries().finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [selectedListId, refreshEntries]);

  const handleCreatedList = useCallback((listId: string) => {
    setCreateDialogOpen(false);
    setSelectedListId(listId);
    refreshLists();
  }, [refreshLists]);

  const confirmDeleteList = useCallback(async () => {
    if (!deleteConfirmId) return;
    const listId = deleteConfirmId;
    setDeleteConfirmId(null);
    try {
      await projectsApi.lists.remove(project.id, listId);
      if (selectedListId === listId) setSelectedListId(null);
      await refreshLists();
    } catch (err) {
      setError(String(err));
    }
  }, [deleteConfirmId, project.id, refreshLists, selectedListId]);

  const confirmRemoveEntry = useCallback(async () => {
    if (!removeConfirmEntry) return;
    const { listId, entryId } = removeConfirmEntry;
    setRemoveConfirmEntry(null);
    try {
      await projectsApi.lists.entries.remove(project.id, listId, entryId);
      await refreshEntries();
    } catch (err) {
      setError(String(err));
    }
  }, [removeConfirmEntry, project.id, refreshEntries]);

  const createEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = quickText.trim();
    if (!text || submitting || !selectedListId) return;
    setSubmitting(true);
    try {
      await projectsApi.lists.entries.create(project.id, selectedListId, { text });
      setQuickText("");
      await refreshEntries();
      quickInputRef.current?.focus();
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const toggleDone = async (entry: ProjectListEntry) => {
    try {
      await projectsApi.lists.entries.update(project.id, entry.list_id, entry.id, { done: entry.done ? 0 : 1 });
      await refreshEntries();
    } catch (err) {
      setError(String(err));
    }
  };

  const updateEntryStatus = async (entry: ProjectListEntry, status: string) => {
    try {
      await projectsApi.lists.entries.update(project.id, entry.list_id, entry.id, { status });
      await refreshEntries();
    } catch (err) {
      setError(String(err));
    }
  };

  const selectedList = lists.find((l) => l.id === selectedListId) ?? EMPTY_LIST;

  return {
    lists,
    selectedListId,
    setSelectedListId,
    entries,
    loading,
    error,
    quickText,
    setQuickText,
    submitting,
    createDialogOpen,
    setCreateDialogOpen,
    deleteConfirmId,
    setDeleteConfirmId,
    removeConfirmEntry,
    setRemoveConfirmEntry,
    showOriginalId,
    setShowOriginalId,
    quickInputRef,
    handleCreatedList,
    confirmDeleteList,
    confirmRemoveEntry,
    createEntry,
    toggleDone,
    updateEntryStatus,
    selectedList,
  };
}
