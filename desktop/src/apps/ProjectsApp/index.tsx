import { useEffect, useState, useCallback } from "react";
import { projectsApi, type Project } from "@/lib/projects";
import { useProcessStore } from "@/stores/process-store";
import { getApp } from "@/registry/app-registry";
import { useIsMobile } from "../../hooks/use-is-mobile";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { MobileSplitView } from "../../components/mobile/MobileSplitView";
import { ProjectList } from "./ProjectList";
import { PillButton } from "@/components/look";
import { ProjectWorkspace } from "./ProjectWorkspace";
import { usePendingDecisions } from "./shell/use-pending-decisions";

// `projectId` is a per-window prop: each Projects window can be pinned to a
// different project (opened via the project list's "open in new window"), so
// the user can view two projects side by side. Omitted for the first window.
// `tab` and `filePath` are deep-link launch props: a notification target can
// open a specific project on a specific tab (and, for the Files tab, a specific
// document). They ride the same prop-merge/launchNonce path as `projectId`.
export function ProjectsApp({
  windowId: _windowId,
  projectId,
  tab,
  filePath,
  taskId,
}: {
  windowId: string;
  projectId?: string;
  tab?: string;
  filePath?: string;
  taskId?: string;
}) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(projectId ?? null);
  // A notification opens its task once. The props of earlier launches stay on the
  // window, so the task counts only for the board and for its own project.
  const [launchTask, setLaunchTask] = useState(tab === "board" ? taskId : undefined);
  const select = (id: string | null) => { setLaunchTask(undefined); setSelectedId(id); };
  const openWindow = useProcessStore((s) => s.openWindow);

  const openInNewWindow = (id: string) => {
    const size = getApp("projects")?.defaultSize ?? { w: 1100, h: 720 };
    openWindow("projects", size, { projectId: id }, { forceNew: true });
  };
  const [error, setError] = useState<string | null>(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [loading, setLoading] = useState(true);
  const isMobile = useIsMobile();
  const decisions = usePendingDecisions(loading ? null : projects.map((p) => p.id));
  const waiting: Record<string, number> = {};
  for (const d of decisions.items ?? []) if (d.project_id) waiting[d.project_id] = (waiting[d.project_id] ?? 0) + 1;

  const refresh = useCallback(async () => {
    try {
      const list = await projectsApi.list("active");
      setProjects(list);
      setError(null);
      // Mobile shows the project list as its own screen; auto-selecting
      // the first project would slide the user straight into the detail
      // view and skip the list. Desktop's split layout shows both at once,
      // so picking up the first project is a useful default there.
      const stillExists = selectedId && list.some((p) => p.id === selectedId);
      if (!stillExists && !isMobile) {
        setSelectedId(list.length > 0 ? list[0]!.id : null);
      } else if (!stillExists) {
        setSelectedId(null);
      }
    } catch {
      setError("Could not load the projects.");
    } finally {
      setLoading(false);
    }
  }, [selectedId, isMobile]);

  // Mount only. `refresh` is derived from selectedId, so depending on its
  // identity re-lists every project on each selection; the focus hook keeps
  // its own latest-callback ref, so it still runs the current closure.
  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useRefreshOnFocus(() => { void refresh(); void decisions.read(); });

  const selected = projects.find((p) => p.id === selectedId) ?? null;

  const listPane = (
    <ProjectList
      projects={projects}
      selectedId={selectedId}
      onSelect={select}
      onCreated={refresh}
      waiting={waiting}
      loading={loading}
    />
  );

  // Desktop sidebar can collapse to a narrow rail so the workspace/chat area
  // gets the room. Mobile uses its own split view, so collapse is desktop-only.
  const desktopListPane = (
    <ProjectList
      projects={projects}
      selectedId={selectedId}
      onSelect={select}
      onCreated={refresh}
      waiting={waiting}
      loading={loading}
      onOpenInNewWindow={openInNewWindow}
      collapsed={sidebarCollapsed}
      onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
    />
  );

  const detailPane = (
    <>
      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-3 px-6 py-3 text-sm text-shell-danger">
          {error}
          <PillButton onClick={() => void refresh()}>Try again</PillButton>
        </div>
      )}
      {selected ? (
        <ProjectWorkspace
          project={selected}
          onChanged={refresh}
          initialTab={tab}
          filePath={filePath}
          taskId={selected.id === projectId ? launchTask : undefined}
          decisions={decisions.items?.filter((d) => d.project_id === selected.id) ?? null}
        />
      ) : (
        <div className="p-8 text-sm text-shell-text/70">{loading ? "Loading projects..." : "Select or create a project."}</div>
      )}
    </>
  );

  if (isMobile) {
    return (
      <MobileSplitView
        list={listPane}
        detail={detailPane}
        selectedId={selectedId}
        onBack={() => select(null)}
        listTitle="Projects"
      />
    );
  }

  // Desktop: the side column and the main column.
  return (
    <div className="flex h-full w-full bg-shell-bg text-shell-text">
      {desktopListPane}
      <main className="flex min-h-0 min-w-0 flex-1 flex-col">
        {detailPane}
      </main>
    </div>
  );
}
