import { useCallback, type RefObject } from "react";
import type { MenuItem } from "@/components/ContextMenu";
import { FolderOpen, FileText, Download, Pencil, Scissors, Copy, Trash2, ClipboardPaste, FolderPlus, Upload } from "lucide-react";
import { createElement } from "react";
import type { FileEntry } from "./files-types";
import { fileUrl, workspaceCopyUrl, workspaceRenameUrl, handlerAppForFile, isProjectLocation } from "./files-utils";

export interface FilesClipboard {
  mode: "cut" | "copy";
  location: string;
  path: string;
  name: string;
}

interface FilesMenusOpts {
  location: string;
  currentPath: string;
  canReadAndDelete: boolean;
  isWritable: boolean;
  clipboard: FilesClipboard | null;
  fileInputRef: RefObject<HTMLInputElement | null>;
  navigateTo: (path: string) => void;
  setError: (msg: string | null) => void;
  setDocViewer: (v: { url: string; title: string } | null) => void;
  handleRename: (file: FileEntry) => void;
  handleNewFolder: () => void;
  handlePaste: () => void;
  askDelete: (file: FileEntry) => void;
  setClipboard: (v: FilesClipboard | null) => void;
}

export function useFilesMenus(opts: FilesMenusOpts) {
  const f = opts;
  const openFile = useCallback((file: FileEntry) => {
    if (file.is_dir) { f.navigateTo(file.path || (f.currentPath ? `${f.currentPath}/${file.name}` : file.name)); return; }
    const url = fileUrl(f.location, file.path || file.name);
    if (!url) { f.setError("Files in shared folders cannot be opened here yet."); return; }
    const lowerName = file.name.toLowerCase();
    const isMarkdown = lowerName.endsWith(".md") || lowerName.endsWith(".markdown");
    if (isMarkdown && isProjectLocation(f.location)) { f.setDocViewer({ url, title: file.name }); return; }
    const handler = handlerAppForFile(file.name);
    if (handler) { window.dispatchEvent(new CustomEvent("taos:open-app", { detail: { app: handler, props: { url } } })); return; }
    if (f.canReadAndDelete) window.open(url, "_blank");
  }, [f]);

  const copySupported = workspaceCopyUrl(f.location) !== null;
  const moveSupported = workspaceRenameUrl(f.location) !== null;
  const pasteAcrossLocation = f.clipboard !== null && f.clipboard.location !== f.location;
  const pasteOpSupported = f.clipboard?.mode === "cut" ? moveSupported : copySupported;
  const canPaste = f.clipboard !== null && !pasteAcrossLocation && pasteOpSupported;

  const buildFileMenu = (file: FileEntry): MenuItem[] => {
    const url = file.is_dir ? null : fileUrl(f.location, file.path || file.name);
    const items: MenuItem[] = [];
    if (file.is_dir || url) items.push({ label: "Open", icon: createElement(file.is_dir ? FolderOpen : FileText, { size: 14 }), action: () => openFile(file) });
    if (!file.is_dir && f.canReadAndDelete && url) items.push({ label: "Download", icon: createElement(Download, { size: 14 }), action: () => window.open(url, "_blank") });
    if (f.isWritable) items.push(
      { label: "", separator: true },
      { label: "Rename", icon: createElement(Pencil, { size: 14 }), disabled: !moveSupported, action: () => f.handleRename(file) },
      { label: "Cut", icon: createElement(Scissors, { size: 14 }), disabled: !moveSupported, action: () => f.setClipboard({ mode: "cut", location: f.location, path: file.path, name: file.name }) },
      { label: "Copy", icon: createElement(Copy, { size: 14 }), disabled: !copySupported, action: () => f.setClipboard({ mode: "copy", location: f.location, path: file.path, name: file.name }) },
    );
    if (f.canReadAndDelete) items.push({ label: "", separator: true }, { label: "Delete", icon: createElement(Trash2, { size: 14, className: "text-shell-danger" }), action: () => f.askDelete(file) });
    return items;
  };

  const buildEmptyMenu = (): MenuItem[] => {
    if (!f.isWritable) return [];
    const pasteLabel = pasteAcrossLocation ? "Paste (unavailable here)" : "Paste";
    return [
      { label: "New Folder", icon: createElement(FolderPlus, { size: 14 }), action: f.handleNewFolder },
      { label: pasteLabel, icon: createElement(ClipboardPaste, { size: 14 }), disabled: !canPaste, action: f.handlePaste },
      { label: "", separator: true },
      { label: "Upload", icon: createElement(Upload, { size: 14 }), action: () => f.fileInputRef.current?.click() },
    ];
  };

  return { openFile, buildFileMenu, buildEmptyMenu };
}
