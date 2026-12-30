import { useState, useEffect, useCallback, useRef } from "react";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { projectsApi, type DocReviewState } from "@/lib/projects";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOnBackendRecovered } from "@/hooks/use-on-backend-recovered";
import { createSseConnection } from "@/lib/sse";
import { useTrash, type TrashSource } from "./use-trash";
import { apiFetch, said } from "./files-api";
import type { ConfirmAction } from "./ConfirmActionDialog";
import type { FilesClipboard } from "./use-files-menus";
import { useFileActions } from "./use-file-actions";
import {
  type FileEntry,
  type SharedFolder,
  type AgentSummary,
  type BuiltInLocation,
  type WorkspaceStats,
  isAgentLocation,
  agentSlug,
  isProjectLocation,
  projectSlug,
  builtinLocationKey,
  isBuiltinLocation,
  builtinId,
  isPhotosLocation,
  workspaceListUrl,
  workspaceWatchUrl,
  workspaceStatsUrl,
} from "./files-utils";

export function useFilesApp({
  rootPath,
  path: initialPath,
}: { rootPath?: string; path?: string }) {
  const isMobile = useIsMobile();
  // `path` opens straight into a sub-directory (e.g. double-clicking a Desktop
  // folder); the load effect fetches currentPath on mount.
  const [currentPath, setCurrentPath] = useState(initialPath ?? "");
  const [location, setLocation] = useState<"workspace" | string>(() => rootPath ?? "workspace");
  const [files, setFiles] = useState<FileEntry[]>([]);
  const [sharedFolders, setSharedFolders] = useState<SharedFolder[]>([]);
  const [builtInLocations, setBuiltInLocations] = useState<BuiltInLocation[]>([]);
  const [agents, setAgents] = useState<AgentSummary[] | null>(null);
  const [agentsExpanded, setAgentsExpanded] = useState(true);
  const [viewMode, setViewMode] = useState<"grid" | "list">("grid");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stats, setStats] = useState<WorkspaceStats | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [sharedExpanded, setSharedExpanded] = useState(true);
  // null = showing sidebar (list pane); non-null = showing file browser (detail pane).
  // An initial path (or rootPath) opens straight into the browser pane.
  const [selectedLocation, setSelectedLocation] = useState<string | null>(
    rootPath ?? (initialPath != null ? "workspace" : null),
  );
  // Remember the last real (non-recycle) location so the Recycle Bin can show
  // that folder's own trash when the user came from an agent/project folder.
  const [lastBrowseLocation, setLastBrowseLocation] = useState<string>(rootPath ?? "workspace");

  // Clipboard for cut/copy/paste. Cross-location paste is out of scope for v1.
  const [clipboard, setClipboard] = useState<FilesClipboard | null>(null);

  const [confirmAction, setConfirmAction] = useState<ConfirmAction | null>(null);
  // The name that is being asked for: of a new folder, or of a file.
  const [nameAsk, setNameAsk] = useState<{ file: FileEntry | null } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // In-app markdown reader: set when a .md/.markdown file is opened from a
  // project: location, replacing the window.open download behaviour. Cleared
  // by DocViewer's Close affordance.
  const [docViewer, setDocViewer] = useState<{ url: string; title: string } | null>(null);

  // Doc-review stamp state (project: locations only)
  const [reviewStates, setReviewStates] = useState<Record<string, string | null>>({});

  const fileInputRef = useRef<HTMLInputElement>(null);

  const fetchReviewStates = useCallback(async (loc: string) => {
    if (!isProjectLocation(loc)) {
      setReviewStates({});
      return;
    }
    const pid = projectSlug(loc);
    try {
      const items = await projectsApi.docReviews.list(pid);
      const map: Record<string, string | null> = {};
      for (const item of items) {
        if (item.review_state) map[item.doc_path] = item.review_state;
      }
      setReviewStates(map);
    } catch {
      setReviewStates({});
    }
  }, []);

  const cycleDocReview = useCallback(
    async (docPath: string, current: string | null) => {
      if (!isProjectLocation(location)) return;
      const pid = projectSlug(location);
      const order: DocReviewState[] = ["awaiting_review", "approved", "changes_requested"];
      const idx = current ? order.indexOf(current as DocReviewState) : 0;
      const next = order[(idx + 1) % order.length]!;
      try {
        await projectsApi.docReviews.set(pid, docPath, next);
        setReviewStates((prev) => {
          const nextMap: Record<string, string | null> = { ...prev, [docPath]: next };
          return nextMap;
        });
      } catch {
        /* write rejected (forbidden / offline): keep the current stamp */
      }
    },
    [location],
  );

  // Workspace locations (user + per-agent + project) allow mutations and the stats
  // endpoint. Shared folders and the recycle bin are read-only here.
  const isWritable = location === "workspace" || isAgentLocation(location) || isProjectLocation(location);
  // The built-in Photos location has no upload / mkdir / rename endpoint, so the
  // mutation affordances stay hidden, but opening, downloading and deleting a
  // photo works exactly as it does in a writable location.
  const canReadAndDelete = isWritable || isPhotosLocation(location);
  const locationTitle =
    location === "recycle"
      ? "Recycle Bin"
      : location === "workspace"
        ? "My Files"
        : isAgentLocation(location)
          ? agents?.find((a) => a.name === agentSlug(location))?.display_name ?? agentSlug(location)
          : isProjectLocation(location)
            ? projectSlug(location)
          : isBuiltinLocation(location)
            ? builtInLocations.find((l) => builtinLocationKey(l.id) === location)?.label
              ?? builtinId(location)
            : location;

  /* ---- Fetch files ---- */
  // Answers can come late or out of turn: only the newest question about the
  // folder on the screen may fill the list.
  const here = `${location}\n${currentPath}`;
  const shown = useRef(here);
  shown.current = here;
  const turn = useRef(0);
  const isShown = useCallback((loc: string, path: string) => shown.current === `${loc}\n${path}`, []);
  const fetchFiles = useCallback(async (path = "", keepError = false) => {
    if (!isShown(location, path)) return;
    const mine = ++turn.current;
    setLoading(true);
    if (!keepError) setError(null);
    try {
      const data = await apiFetch<FileEntry[]>(workspaceListUrl(location, path));
      if (mine !== turn.current) return;
      // Shared folders return a shallower shape; normalise for the UI.
      setFiles(Array.isArray(data) ? data.map((f) => ({ ...f, is_dir: f.is_dir ?? false, path: f.path ?? f.name })) : []);
    } catch (e: unknown) {
      if (mine === turn.current) setError(said(e, "The controller did not answer."));
    } finally {
      if (mine === turn.current) setLoading(false);
    }
  }, [isShown, location]);

  const navigateTo = useCallback((path: string) => {
    setCurrentPath(path);
  }, []);

  const goUp = useCallback(() => {
    if (!currentPath) return;
    const parts = currentPath.split("/").filter(Boolean);
    parts.pop();
    navigateTo(parts.join("/"));
  }, [currentPath, navigateTo]);

  /* ---- Effects ---- */
  useEffect(() => {
    setFiles([]);
    setNotice(null);
    if (location === "recycle") {
      turn.current++; // the bin is no folder; what is still on its way is dropped
      setLoading(false);
      setError(null);
      return;
    }
    void fetchFiles(currentPath);
  }, [currentPath, fetchFiles, location]);

  // fetchFiles defaults its path to the workspace root, and the hook calls its
  // refetch with no arguments — so it has to be handed the current directory.
  const refreshCurrentDir = useCallback(
    () => (location === "recycle" ? Promise.resolve() : fetchFiles(currentPath)),
    [fetchFiles, currentPath, location],
  );
  useRefreshOnFocus(refreshCurrentDir);

  // Refetch current directory when the backend recovers so a window that
  // was stuck on the initial loading state gets its data.
  useOnBackendRecovered(refreshCurrentDir);

  // Live updates via SSE — supports both the user workspace and per-agent
  // workspaces. Shared folders don't expose a watch stream, so the SSE setup
  // is skipped for them (workspaceWatchUrl returns null).
  useEffect(() => {
    const url = workspaceWatchUrl(location, currentPath);
    if (!url) return;
    return createSseConnection({
      url,
      onMessage: (event) => {
        try {
          const data = JSON.parse(event.data);
          if (Array.isArray(data)) {
            turn.current++; // newer than any answer still on its way
            setLoading(false);
            setFiles(data);
          }
        } catch {
          // Ignore malformed events
        }
      },
    });
  }, [currentPath, location]);

  useEffect(() => {
    apiFetch<SharedFolder[]>("/api/shared-folders")
      .then((d) => setSharedFolders(Array.isArray(d) ? d : []))
      .catch(() => setSharedFolders([]));
  }, []);

  // Built-in locations (Photos). The server lists only the ones whose directory
  // exists, so a device without a Pictures folder lists no Photos entry.
  useEffect(() => {
    apiFetch<BuiltInLocation[]>("/api/files/locations")
      .then((d) => setBuiltInLocations(Array.isArray(d) ? d : []))
      .catch(() => setBuiltInLocations([]));
  }, []);

  useEffect(() => {
    apiFetch<AgentSummary[]>("/api/agents")
      .then((d) => setAgents(Array.isArray(d) ? d : []))
      .catch(() => setAgents([]));
  }, []);

  useEffect(() => {
    const url = workspaceStatsUrl(location);
    if (!url) {
      setStats(null);
      return;
    }
    apiFetch<WorkspaceStats>(url)
      .then(setStats)
      .catch(() => setStats(null));
  }, [location]);

  // Refresh doc-review badges whenever we switch project locations.
  useEffect(() => {
    fetchReviewStates(location);
  }, [location, fetchReviewStates]);

  /* ---- Recycle bin / trash ---- */
  const agentLabel = (name: string) => agents?.find((a) => a.name === name)?.display_name || name;
  const trash = useTrash(agentLabel);

  /* ---- Actions ---- */
  const { createFolder, handleUpload, handleDelete, askDelete, renameFile, handlePaste, onDragEnter, onDragLeave, onDragOver, onDrop } = useFileActions({
    location, currentPath, files, clipboard, setClipboard, setError, setUploading, setDragging, setConfirmAction, setNotice, fetchFiles, isShown,
  });

  /* ---- Breadcrumbs ---- */
  const pathSegments = currentPath ? currentPath.split("/").filter(Boolean) : [];

  /* ---- Sort: folders first, then alphabetical ---- */
  const sortedFiles = [...files].sort((a, b) => {
    if (a.is_dir !== b.is_dir) return a.is_dir ? -1 : 1;
    return a.name.localeCompare(b.name);
  });

  /* ---- Sidebar (list pane) ---- */
  const onSelectLocation = (loc: string) => {
    setLocation(loc);
    setCurrentPath("");
    setSelectedLocation(loc);
    if (loc !== "recycle") setLastBrowseLocation(loc);
  };
  const openRecycle = () => {
    const from = location === "recycle" ? lastBrowseLocation : location;
    const source: TrashSource | null = isAgentLocation(from)
      ? { kind: "agent", key: agentSlug(from), label: agentLabel(agentSlug(from)) }
      : isProjectLocation(from) ? { kind: "project", key: projectSlug(from), label: projectSlug(from) } : null;
    setLastBrowseLocation(from);
    setLocation("recycle");
    setCurrentPath("");
    setSelectedLocation("recycle");
    trash.open(source);
  };
  return {
    isMobile, currentPath, location, sharedFolders, builtInLocations, agents, agentsExpanded, setAgentsExpanded,
    viewMode, setViewMode, loading, error, setError, notice, setNotice, stats, dragging, uploading, sharedExpanded, setSharedExpanded,
    selectedLocation, setSelectedLocation, clipboard, setClipboard, confirmAction, setConfirmAction, nameAsk, setNameAsk, docViewer, setDocViewer,
    trash, reviewStates, fileInputRef, cycleDocReview, isWritable, canReadAndDelete, locationTitle,
    fetchFiles, navigateTo, goUp, createFolder, handleUpload, handleDelete, askDelete, renameFile, handlePaste,
    onDragEnter, onDragLeave, onDragOver, onDrop, pathSegments, sortedFiles, onSelectLocation, openRecycle,
  };
}
