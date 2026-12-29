import { useEffect, useMemo, useState } from "react";
import { projectsApi, type Project } from "@/lib/projects";
import { useWorkspaceData } from "./workspace/use-workspace-data";
import { dirOf, isTab, readElementParam, readTaskParam, setElementParam, setTaskParam, TABS, type Tab } from "./workspace/url";
export type { Tab };
import { ProjectTaskList } from "./ProjectTaskList";
import { ProjectMembers } from "./ProjectMembers";
import { ProjectActivity } from "./ProjectActivity";
import { ProjectDecisions } from "./ProjectDecisions";
import { ProjectRoutines } from "./ProjectRoutines";
import { ProjectBoard } from "./board/ProjectBoard";
import { TaskModal } from "./board/TaskModal";
import { FilesApp } from "@/apps/FilesApp";
import { MessagesApp } from "@/apps/MessagesApp";
import { CanvasView } from "./canvas/CanvasView";
import { ProjectWorkspacePane } from "./ProjectWorkspacePane";
import { derivePresence } from "./presence";
import { useIsMobile } from "../../hooks/use-is-mobile";
import { WorkspaceTabPills } from "../../components/mobile/WorkspaceTabPills";
import { ProjectFab } from "./mobile/ProjectFab";
import { TaskCreateSheet } from "./mobile/TaskCreateSheet";
import { defaultTabForType } from "./elements/types";
import { ElementGrid } from "./elements/ElementGrid";
import { ElementCreateDialog } from "./elements/ElementCreateDialog";
import styles from "./ProjectsApp.module.css";

import { CommunityView } from "./CommunityView";
import { ProjectLists } from "./ProjectLists";

export function ProjectWorkspace({ project, onChanged, initialTab, filePath }: { project: Project; onChanged: () => void; initialTab?: string; filePath?: string }) {
  const isMobile = useIsMobile();
  const [tab, setTab] = useState<Tab>(() => (isTab(initialTab) ? initialTab : "workspace"));
  const [openTaskId, setOpenTaskId] = useState<string | null>(() => readTaskParam());
  const [taskRev, setTaskRev] = useState(0);
  const [createSheetOpen, setCreateSheetOpen] = useState(false);
  const [activeElementId, setActiveElementId] = useState<string | null>(() => readElementParam());
  const [createDialogOpen, setCreateDialogOpen] = useState(false);
  const { currentUserId, authResolved, members, elements, setElements, agentName, memberLabel, memberOptions } = useWorkspaceData(
    project.id,
    (el) => { setTab(defaultTabForType(el.type)); },
  );
  // The deep-linked document (from a notification target). Threaded into the
  // Files tab so a review link lands on the right document.
  const [deepFilePath, setDeepFilePath] = useState<string | null>(filePath ?? null);

  // Deep-link launch props arrive both on first mount and, for an already-open
  // Projects window, on a prop merge that bumps the window launchNonce. React to
  // the merged props so a notification click navigates the workspace in place.
  useEffect(() => {
    if (isTab(initialTab)) setTab(initialTab);
    if (filePath) setDeepFilePath(filePath);
  }, [initialTab, filePath]);

  const handleCreateTask = async ({ title }: { title: string }) => {
    await projectsApi.tasks.create(project.id, { title });
    window.dispatchEvent(
      new CustomEvent("projects:tasks-refresh", { detail: { projectId: project.id } }),
    );
  };

  // Mobile pill order: surface Messages right after Workspace so it is reachable
  // without scrolling (on mobile Messages is its own full page, not a squeezed
  // pane inside Workspace).
  const mobileTabOrder: Tab[] = ["workspace", "messages", "board", "tasks", "canvas", "files", "members", "activity", "decisions", "routines", "community", "lists"];
  const tabPills = mobileTabOrder.map((t) => ({
    id: t,
    label: t.charAt(0).toUpperCase() + t.slice(1),
  }));

  useEffect(() => {
    const onPop = () => {
      setOpenTaskId(readTaskParam());
      const el = readElementParam();
      setActiveElementId(el);
      if (el) {
        const found = elements.find((e) => e.id === el);
        if (found) setTab(defaultTabForType(found.type));
      }
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [elements]);

  const presence = useMemo(
    () => derivePresence({ ownerInitial: "Y", members, agentName }),
    [members, agentName],
  );

  const isLead = useMemo(() => {
    if (!currentUserId) return false;
    return members.some(m => m.member_id === currentUserId && (m.is_lead === 1 || m.member_id === project.lead_member_id));
  }, [members, currentUserId, project.lead_member_id]);

  const openTask = (id: string) => { setTaskParam(id); setOpenTaskId(id); };
  const closeTask = () => { setTaskParam(null); setOpenTaskId(null); };

  // Element drill-in: scope the board/canvas/files to the element and land on
  // its type's preferred tab. The id rides the URL for deep links.
  const openElement = (id: string) => {
    const el = elements.find((e) => e.id === id);
    if (!el) return;
    setElementParam(id);
    setActiveElementId(id);
    setTab(defaultTabForType(el.type));
  };
  const openProjectView = () => {
    setElementParam(null);
    setActiveElementId(null);
    setTab("workspace");
  };
  const refreshElements = () => {
    projectsApi.elements
      .list(project.id)
      .then((rows) => setElements(Array.isArray(rows) ? rows : []))
      .catch(() => {});
  };

  // Selecting the workspace tab returns to the element overview grid (clears
  // any drilled-in element). This is the breadcrumb's "project" home too.
  const selectTab = (t: Tab) => {
    if (t === "workspace") {
      setElementParam(null);
      setActiveElementId(null);
    }
    setTab(t);
  };

  // The element we are currently scoped to, validated against the live list so
  // a stale/removed id never silently scopes the board.
  const scopedElement =
    activeElementId && elements.some((e) => e.id === activeElementId)
      ? elements.find((e) => e.id === activeElementId)!
      : null;
  const scopedElementId = scopedElement ? scopedElement.id : null;

  return (
    <div className="flex flex-col h-full min-h-0">
      <header className={styles.header}>
        <div className={styles.titleRow}>
          <h1 title={project.name}>{project.name}</h1>
          {!isMobile && presence.length > 0 && (
            <div className={styles.presence}>
              <div className={styles.stack}>
                {presence.map((f) => (
                  <span
                    key={f.id}
                    className={`${styles.av} ${f.kind === "agent" ? styles.avAgent : styles.avHuman}`}
                    title={f.title}
                  >
                    {f.initial}
                    <span className={styles.avRing} aria-hidden />
                  </span>
                ))}
              </div>
              <span className={styles.presenceLbl}>
                {presence.length} {presence.length === 1 ? "here" : "here now"}
              </span>
            </div>
          )}
        </div>
        {project.description && (
          <p className={styles.desc} title={project.description}>{project.description}</p>
        )}
        {isMobile ? (
          <WorkspaceTabPills
            tabs={tabPills}
            active={tab}
            onSelect={(id) => selectTab(id as Tab)}
          />
        ) : (
          <nav className={styles.tabs} role="tablist">
            {TABS.map((t) => (
              <button
                key={t}
                type="button"
                role="tab"
                id={`workspace-tab-${t}`}
                aria-selected={tab === t}
                aria-controls={`workspace-tabpanel-${t}`}
                onClick={() => selectTab(t)}
                className={`${styles.tab} ${tab === t ? styles.tabOn : ""}`}
              >
                {t}
              </button>
            ))}
          </nav>
        )}
      </header>

      {scopedElement && (
        <nav className={styles.breadcrumb} aria-label="Breadcrumb">
          <button type="button" className={styles.crumb} onClick={openProjectView}>
            {project.name}
          </button>
          <span className={styles.crumbSep} aria-hidden>/</span>
          <span className={`${styles.crumb} ${styles.crumbOn}`} aria-current="page">
            {scopedElement.name}
          </span>
        </nav>
      )}

      <div
        className={tab === "workspace" ? styles.panel : styles.panelPad}
        role="tabpanel"
        id={`workspace-tabpanel-${tab}`}
        aria-labelledby={`workspace-tab-${tab}`}
      >
        {tab === "workspace" && (
          elements.length > 0 ? (
            <ElementGrid
              project={project}
              elements={elements}
              assigneeName={memberLabel}
              onOpenElement={openElement}
              onAddElement={() => setCreateDialogOpen(true)}
              onOpenProject={openProjectView}
            />
          ) : (
            <ProjectWorkspacePane project={project} />
          )
        )}
        {tab === "board" && (
          <>
            {!authResolved ? (
              <div className="text-sm text-shell-text-secondary">Loading board…</div>
            ) : currentUserId ? (
              <ProjectBoard
                projectId={project.id}
                currentUserId={currentUserId}
                isLead={isLead}
                elementId={scopedElementId}
                onOpenTask={openTask}
                onTaskEvent={() => setTaskRev((n) => n + 1)}
              />
            ) : (
              <div className="text-sm text-shell-text-secondary">Sign in required to view the board.</div>
            )}
            {currentUserId && (
              <TaskModal
                projectId={project.id}
                taskId={openTaskId}
                liveRev={taskRev}
                currentUserId={currentUserId}
                onClose={closeTask}
              />
            )}
          </>
        )}
        {tab === "canvas" && (
          <CanvasView
            projectId={project.id}
            projectSlug={project.slug}
            elementId={scopedElementId}
          />
        )}
        {tab === "tasks" && <ProjectTaskList projectId={project.id} />}
        {tab === "files" && (
          <FilesApp
            key={
              scopedElement
                ? `project-files-${project.id}-${scopedElement.slug}`
                : deepFilePath
                  ? `project-files-${project.id}-${deepFilePath}`
                  : `project-files-${project.id}`
            }
            windowId={`project-files-${project.id}`}
            rootPath={`project:${project.slug}`}
            path={scopedElement?.slug ?? (deepFilePath ? dirOf(deepFilePath) : undefined)}
          />
        )}
        {tab === "messages" && (
          <MessagesApp
            key={project.id}
            windowId={`project-messages-${project.id}`}
            scope={{ projectId: project.id }}
          />
        )}
        {tab === "members" && <ProjectMembers project={project} onChanged={onChanged} />}
        {tab === "activity" && <ProjectActivity projectId={project.id} />}
        {tab === "decisions" && <ProjectDecisions projectId={project.id} />}
        {tab === "routines" && <ProjectRoutines project={project} />}
        {tab === "community" && <CommunityView projectId={project.id} />}
        {tab === "lists" && <ProjectLists project={project} />}
      </div>

      {isMobile && (tab === "tasks" || tab === "board") && (
        <>
          <ProjectFab onClick={() => setCreateSheetOpen(true)} />
          <TaskCreateSheet
            open={createSheetOpen}
            onClose={() => setCreateSheetOpen(false)}
            onSubmit={handleCreateTask}
          />
        </>
      )}

      {createDialogOpen && (
        <ElementCreateDialog
          projectId={project.id}
          memberOptions={memberOptions}
          onClose={() => setCreateDialogOpen(false)}
          onCreated={() => {
            setCreateDialogOpen(false);
            refreshElements();
          }}
        />
      )}
    </div>
  );
}
