import { useCallback, useRef } from "react";
import type { FileEntry } from "./files-types";
import { apiFetch, said } from "./files-api";
import type { ConfirmAction } from "./ConfirmActionDialog";
import type { FilesClipboard } from "./use-files-menus";
import { workspaceMkdirUrl, workspaceUploadUrl, workspaceDeleteUrl, workspaceRenameUrl, workspaceCopyUrl, nextCopyName, isAgentLocation, isProjectLocation } from "./files-utils";

export function useFileActions(opts: {
  location: string; currentPath: string; files: FileEntry[];
  clipboard: FilesClipboard | null;
  setClipboard: (v: FilesClipboard | null) => void;
  setError: (v: string | null) => void;
  setUploading: (v: boolean) => void;
  setDragging: (v: boolean) => void;
  setConfirmAction: (v: ConfirmAction | null) => void;
  /** Something that went well and is worth saying. */
  setNotice: (v: string | null) => void;
  fetchFiles: (path?: string, keepError?: boolean) => Promise<void>;
  /** Is this folder still the one on the screen? */
  isShown: (location: string, path: string) => boolean;
}) {
  const { location, currentPath, files, clipboard, setClipboard, setError, setUploading, setDragging, setConfirmAction, setNotice, fetchFiles, isShown } = opts;
  const dragCounter = useRef(0);

  /** null when it worked, else the reason: the dialog shows it. */
  const createFolder = useCallback(async (name: string): Promise<string | null> => {
    const mkdirUrl = workspaceMkdirUrl(location);
    if (!mkdirUrl) return "New folders cannot be made here.";
    try {
      await apiFetch(mkdirUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: currentPath ? `${currentPath}/${name}` : name }),
      });
      void fetchFiles(currentPath);
      return null;
    } catch (e: unknown) {
      return said(e, "The controller did not answer. The folder was not made.");
    }
  }, [currentPath, fetchFiles, location]);

  const handleUpload = useCallback(async (fileList: FileList | null) => {
    // copied at once: the input is emptied after this call, and its list with it
    const chosen = Array.from(fileList ?? []);
    if (chosen.length === 0) return;
    setUploading(true);
    setError(null);
    try {
      const uploadUrl = workspaceUploadUrl(location, currentPath);
      // A location with no upload endpoint (the built-in Photos folder) is not a
      // write target, so a dropped file is ignored rather than posted to a 404.
      if (!uploadUrl) return;
      for (const file of chosen) {
        const form = new FormData();
        form.append("file", file);
        await apiFetch(uploadUrl, { method: "POST", body: form });
      }
    } catch (e: unknown) {
      setError(`Not everything was uploaded. ${said(e, "The controller did not answer.")}`);
    } finally {
      setUploading(false);
      void fetchFiles(currentPath, true); // what did arrive is shown beside the reason
    }
  }, [currentPath, location, fetchFiles]);

  /** null when it worked, else the reason: the dialog shows it. */
  const handleDelete = useCallback(async (filePath: string): Promise<string | null> => {
    const delUrl = workspaceDeleteUrl(location, filePath);
    if (!delUrl) return "Nothing can be deleted here.";
    try {
      await apiFetch(delUrl, { method: "DELETE" });
      void fetchFiles(currentPath);
      // the notice and its button speak of the folder on the screen
      if ((isAgentLocation(location) || isProjectLocation(location)) && isShown(location, currentPath)) {
        setNotice(`“${filePath.split("/").pop()}” is in this folder's Recycle Bin.`);
      }
      return null;
    } catch (e: unknown) {
      return `Not deleted. ${said(e, "The controller did not answer.")}`;
    }
  }, [currentPath, fetchFiles, isShown, location, setNotice]);

  const askDelete = useCallback((file: FileEntry) => {
    setConfirmAction({ kind: "delete-file", file });
  }, []);

  const renameFile = useCallback(async (file: FileEntry, name: string): Promise<string | null> => {
    const renameUrl = workspaceRenameUrl(location);
    if (!renameUrl) return "Nothing can be renamed here.";
    try {
      await apiFetch(renameUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ src: file.path, dst: currentPath ? `${currentPath}/${name}` : name }),
      });
      void fetchFiles(currentPath);
      return null;
    } catch (e: unknown) {
      return said(e, "The controller did not answer. Nothing was renamed.");
    }
  }, [currentPath, fetchFiles, location]);

  const handlePaste = useCallback(async () => {
    if (!clipboard) return;
    // Cross-location paste is not supported in v1.
    if (clipboard.location !== location) return;
    const url = clipboard.mode === "copy" ? workspaceCopyUrl(location) : workspaceRenameUrl(location);
    if (!url) return;

    let name = clipboard.name;
    let dst = currentPath ? `${currentPath}/${name}` : name;

    if (dst === clipboard.path) {
      // Pasting into the same directory the item came from.
      if (clipboard.mode === "cut") {
        // Moving onto itself is a no-op.
        setClipboard(null);
        return;
      }
      // Copy: duplicate in place under a non-colliding name.
      const taken = new Set(files.map((f) => f.name));
      name = nextCopyName(clipboard.name, taken);
      dst = currentPath ? `${currentPath}/${name}` : name;
    }

    try {
      await apiFetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ src: clipboard.path, dst }),
      });
      if (clipboard.mode === "cut") setClipboard(null);
      fetchFiles(currentPath);
    } catch (e: unknown) {
      setError(`Not pasted. ${said(e, "The controller did not answer.")}`);
    }
  }, [clipboard, currentPath, fetchFiles, files, location]);


  const onDragEnter = (e: React.DragEvent) => { e.preventDefault(); dragCounter.current++; setDragging(true); };
  const onDragLeave = (e: React.DragEvent) => { e.preventDefault(); dragCounter.current--; if (dragCounter.current <= 0) { dragCounter.current = 0; setDragging(false); } };
  const onDragOver = (e: React.DragEvent) => { e.preventDefault(); };
  const onDrop = (e: React.DragEvent) => { e.preventDefault(); dragCounter.current = 0; setDragging(false); handleUpload(e.dataTransfer.files); };

  return { createFolder, handleUpload, handleDelete, askDelete, renameFile, handlePaste, onDragEnter, onDragLeave, onDragOver, onDrop };
}
