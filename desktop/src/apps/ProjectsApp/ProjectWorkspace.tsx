import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { projectsApi, type Project } from "@/lib/projects";
import { useWorkspaceData } from "./workspace/use-workspace-data";
import { dirOf, isTab, readElementParam, readTaskParam, setElementParam, setTaskParam, type Tab } from "./workspace/url";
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
import { useIsMobile } from "../../hooks/use-is-mobile";
import { ProjectFab } from "./mobile/ProjectFab";
import { TaskCreateSheet } from "./mobile/TaskCreateSheet";
import { defaultTabForType } from "./elements/types";
import { ElementGrid } from "./elements/ElementGrid";
import { ElementCreateDialog } from "./elements/ElementCreateDialog";

import { Overview } from "./overview/Overview";
import { ProjectHeader } from "./workspace/ProjectHeader";
import { ProjectTabs } from "./workspace/ProjectTabs";
import type { PendingDecision } from "./shell/use-pending-decisions";
import { CommunityView } from "./CommunityView";
import { ProjectLists } from "./ProjectLists";

export function ProjectWorkspace({ project, onChanged, initialTab, filePath, taskId, decisions = null }: { project: Project; onChanged: () => void; initialTab?: string; filePath?: string; taskId?: string; decisions?: PendingDecision[] | null }) {
  const isMobile = useIsMobile();
  const [tab, setTab] = useState<Tab>(() => (isTab(initialTab) ? initialTab : "workspace"));
  const [openTaskId, setOpenTaskId] = useState<string | null>(() => taskId ?? readTaskParam());
  const [taskRev, setTaskRev] = useState(0);
  const [createSheetOpen, setCreateSheetOpen] = useState(false);
  const [activeElementId, setActiveElementId] = useState<string | null>(() => readElementParam());
  const [createDialogOpen, setCreateDialogOpen] = useState(false);
  const { userName, membersKnown, reloadMembers, currentUserId, authResolved, members, elements, setElements, memberLabel, memberOptions } = useWorkspaceData(
    project.id,
    (el) => { setActiveElementId(el.id); setTab(defaultTabForType(el.type)); },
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
    if (taskId) {
      setOpenTaskId(taskId);
      setTab("board");
    }
  }, [initialTab, filePath, taskId]);

  const handleCreateTask = async ({ title }: { title: string }) => {
    await projectsApi.tasks.create(project.id, { title });
    window.dispatchEvent(
      new CustomEvent("projects:tasks-refresh", { detail: { projectId: project.id } }),
    );
  };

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

  const isLead = useMemo(() => {
    if (!currentUserId) return false;
    return members.some(m => m.member_id === currentUserId && (m.is_lead === 1 || m.member_id === project.lead_member_id));
  }, [members, currentUserId, project.lead_member_id]);

  // "New card" and "Invite" from the header, on any tab.
  const [invite, setInvite] = useState(false);
  const inviteShown = useCallback(() => setInvite(false), []);
  const openInvite = () => { setInvite(true); selectTab("members"); };
  const shownProject = useRef(project.id);
  shownProject.current = project.id;

  const nameOf = (id: string) => (id === currentUserId ? "You" : memberLabel(id));
  const isPerson = (id: string) => id === currentUserId || members.some((m) => m.member_id === id && m.member_kind === "human");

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
      .then((rows) => { if (shownProject.current === project.id) setElements(Array.isArray(rows) ? rows : []); })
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
    <div className="relative flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 flex-col gap-4 px-8 pt-6 max-md:gap-3 max-md:px-4 max-md:pt-3">
        <ProjectHeader
          project={project}
          members={membersKnown ? members : null}
          userId={currentUserId}
          userName={userName}
          nameOf={memberLabel}
          compact={isMobile}
          onInvite={openInvite}
          onNewCard={isMobile && (tab === "tasks" || tab === "board") ? undefined : () => setCreateSheetOpen(true)}
        />
        <ProjectTabs active={tab} onSelect={selectTab} phone={isMobile} />
        {scopedElement && (
          <nav className="flex items-center gap-2 text-sm" aria-label="Breadcrumb">
            <button type="button" className="rounded-full px-2 py-1 font-semibold text-shell-text/70 outline-none hover:text-shell-text focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11" onClick={openProjectView}>
              {project.name}
            </button>
            <span className="text-shell-text/70" aria-hidden>/</span>
            <span className="font-semibold" aria-current="page">{scopedElement.name}</span>
          </nav>
        )}
      </div>

      {/* keyed by project: nothing on a tab outlives its project */}
      <div
        key={project.id}
        className="flex min-h-0 flex-1 flex-col overflow-auto px-8 py-4 max-md:px-4"
        role="tabpanel"
        id={`workspace-tabpanel-${tab}`}
        aria-labelledby={`workspace-tab-${tab}`}
      >
        {tab === "workspace" && (
          <div className="flex flex-col gap-6">
            <Overview
              project={project}
              decisions={decisions}
              nameOf={nameOf}
              isPerson={isPerson}
              onOpenCard={(id) => { openTask(id); setTab("board"); }}
              onOpenFiles={() => setTab("files")}
            />
            {elements.length > 0 ? (
              <ElementGrid
                project={project}
                elements={elements}
                assigneeName={memberLabel}
                onOpenElement={openElement}
                onAddElement={() => setCreateDialogOpen(true)}
                onOpenProject={() => selectTab("board")}
              />
            ) : (
              <button type="button" onClick={() => setCreateDialogOpen(true)} className="self-start rounded-full bg-shell-surface-active px-4 py-2 text-[13px] font-semibold outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11">
                + Add element
              </button>
            )}
          </div>
        )}
        {tab === "board" && (
          <>
            {!authResolved ? (
              <div className="text-sm text-shell-text/70">Loading board…</div>
            ) : currentUserId ? (
              <ProjectBoard
                projectId={project.id}
                currentUserId={currentUserId}
                isLead={isLead}
                elementId={scopedElementId}
                nameOf={memberLabel}
                isPerson={isPerson}
                openTaskId={openTaskId}
                onOpenTask={openTask}
                onTaskEvent={() => setTaskRev((n) => n + 1)}
              />
            ) : (
              <div className="text-sm text-shell-text/70">Sign in required to view the board.</div>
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
        {tab === "members" && <ProjectMembers project={project} onChanged={() => { reloadMembers(); onChanged(); }} invite={invite} onInviteShown={inviteShown} />}
        {tab === "activity" && <ProjectActivity projectId={project.id} />}
        {tab === "decisions" && <ProjectDecisions projectId={project.id} />}
        {tab === "routines" && <ProjectRoutines project={project} />}
        {tab === "community" && <CommunityView projectId={project.id} />}
        {tab === "lists" && <ProjectLists project={project} />}
      </div>

      {isMobile && (tab === "tasks" || tab === "board") && (
        <>
          <ProjectFab onClick={() => setCreateSheetOpen(true)} />
        </>
      )}

      <TaskCreateSheet
        open={createSheetOpen}
        onClose={() => setCreateSheetOpen(false)}
        onSubmit={handleCreateTask}
      />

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
