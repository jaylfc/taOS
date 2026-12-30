import { Folder, File, FileText, FileImage, FileVideo, FileAudio, FileCode, FileArchive, Images } from "lucide-react";
export * from "./files-types";

export function formatSize(bytes: number): string {
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  const val = bytes / Math.pow(1024, i);
  return `${val < 10 ? val.toFixed(1) : Math.round(val)} ${units[i]}`;
}

export function formatDate(timestamp: number): string {
  if (!timestamp) return "—";
  const date = new Date(timestamp * 1000);
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  const diffMins = Math.floor(diffMs / 60000);
  if (diffMins < 1) return "Just now";
  if (diffMins < 60) return `${diffMins}m ago`;
  const diffHrs = Math.floor(diffMins / 60);
  if (diffHrs < 24) return `${diffHrs}h ago`;
  const diffDays = Math.floor(diffHrs / 24);
  if (diffDays < 7) return `${diffDays}d ago`;
  return date.toLocaleDateString();
}

export const EXT_ICONS: Record<string, typeof File> = {
  png: FileImage, jpg: FileImage, jpeg: FileImage, gif: FileImage, svg: FileImage, webp: FileImage, bmp: FileImage,
  mp4: FileVideo, mkv: FileVideo, avi: FileVideo, mov: FileVideo, webm: FileVideo,
  mp3: FileAudio, wav: FileAudio, ogg: FileAudio, flac: FileAudio, aac: FileAudio,
  ts: FileCode, tsx: FileCode, js: FileCode, jsx: FileCode, py: FileCode, rs: FileCode, go: FileCode,
  c: FileCode, cpp: FileCode, h: FileCode, java: FileCode, rb: FileCode, sh: FileCode, json: FileCode,
  yaml: FileCode, yml: FileCode, toml: FileCode, xml: FileCode, html: FileCode, css: FileCode,
  txt: FileText, md: FileText, log: FileText, csv: FileText, pdf: FileText, doc: FileText, docx: FileText,
  zip: FileArchive, tar: FileArchive, gz: FileArchive, bz2: FileArchive, "7z": FileArchive, rar: FileArchive,
};

export const IMAGE_EXTS = new Set(["png", "jpg", "jpeg", "gif", "webp", "bmp", "svg"]);
export function isImage(name: string): boolean {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  return IMAGE_EXTS.has(ext);
}

export const TEXT_EXTS = new Set(["txt", "md", "markdown", "log", "csv", "json", "yaml", "yml", "toml", "xml", "html", "css", "js", "ts", "tsx", "py", "rs", "go", "c", "cpp", "h", "java", "rb", "sh", "gitignore", "env"]);
export function isText(name: string): boolean {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  return TEXT_EXTS.has(ext);
}

export const AUDIO_EXTS = new Set(["mp3", "wav", "ogg", "flac", "aac"]);
export const VIDEO_EXTS = new Set(["mp4", "mkv", "avi", "mov", "webm"]);
export function isMedia(name: string): boolean {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  return AUDIO_EXTS.has(ext) || VIDEO_EXTS.has(ext);
}

export function handlerAppForFile(name: string): string | null {
  if (isText(name)) return "text-editor";
  if (isImage(name)) return "image-viewer";
  if (isMedia(name)) return "media-player";
  return null;
}

export const AGENT_LOCATION_PREFIX = "agent:";
export function isAgentLocation(location: string): boolean {
  return location.startsWith(AGENT_LOCATION_PREFIX);
}
export function agentSlug(location: string): string {
  return location.slice(AGENT_LOCATION_PREFIX.length);
}

export const PROJECT_LOCATION_PREFIX = "project:";
export function isProjectLocation(loc: string): boolean {
  return loc.startsWith(PROJECT_LOCATION_PREFIX);
}
export function projectSlug(loc: string): string {
  return loc.slice(PROJECT_LOCATION_PREFIX.length);
}

export const BUILTIN_LOCATION_PREFIX = "builtin:";
export function builtinLocationKey(id: string): string {
  return `${BUILTIN_LOCATION_PREFIX}${id}`;
}
export function isBuiltinLocation(loc: string): boolean {
  return loc.startsWith(BUILTIN_LOCATION_PREFIX);
}
export function builtinId(loc: string): string {
  return loc.slice(BUILTIN_LOCATION_PREFIX.length);
}

export const PHOTOS_LOCATION_ID = "photos";
export function isPhotosLocation(loc: string): boolean {
  return isBuiltinLocation(loc) && builtinId(loc) === PHOTOS_LOCATION_ID;
}

export const BUILT_IN_LOCATION_ICONS: Record<string, typeof Folder> = {
  [PHOTOS_LOCATION_ID]: Images,
};
export function getBuiltInLocationIcon(id: string): typeof Folder {
  return BUILT_IN_LOCATION_ICONS[id] ?? Folder;
}

export function fileUrl(location: "workspace" | string, path: string): string | null {
  const encoded = encodeURIComponent(path);
  if (location === "workspace") return `/api/workspace/files/${encoded}`;
  if (isPhotosLocation(location)) return `/api/photos/files/${encoded}`;
  if (isAgentLocation(location)) return `/api/agents/${encodeURIComponent(agentSlug(location))}/workspace/files/${encoded}`;
  if (isProjectLocation(location)) return `/api/projects/${encodeURIComponent(projectSlug(location))}/files/${encoded}`;
  return null;
}

export function workspaceListUrl(location: "workspace" | string, path: string): string {
  const qs = path ? `?path=${encodeURIComponent(path)}` : "";
  if (location === "workspace") return `/api/workspace/files${qs}`;
  if (isPhotosLocation(location)) return `/api/photos/files${qs}`;
  if (isAgentLocation(location)) return `/api/agents/${encodeURIComponent(agentSlug(location))}/workspace/files${qs}`;
  if (isProjectLocation(location)) return `/api/projects/${encodeURIComponent(projectSlug(location))}/files${qs}`;
  return `/api/shared-folders/${encodeURIComponent(location)}/files`;
}

export function workspaceWatchUrl(location: "workspace" | string, path: string): string | null {
  const qs = path ? `?path=${encodeURIComponent(path)}` : "";
  if (location === "workspace") return `/api/workspace/files/watch${qs}`;
  if (isAgentLocation(location)) return `/api/agents/${encodeURIComponent(agentSlug(location))}/workspace/files/watch${qs}`;
  if (isProjectLocation(location)) return `/api/projects/${encodeURIComponent(projectSlug(location))}/files/watch${qs}`;
  return null;
}

export function workspaceUploadUrl(location: "workspace" | string, path: string): string | null {
  const qs = path ? `?path=${encodeURIComponent(path)}` : "";
  if (location === "workspace") return `/api/workspace/files/upload${qs}`;
  if (isPhotosLocation(location)) return null;
  if (isAgentLocation(location)) return `/api/agents/${encodeURIComponent(agentSlug(location))}/workspace/files/upload${qs}`;
  if (isProjectLocation(location)) return `/api/projects/${encodeURIComponent(projectSlug(location))}/files/upload${qs}`;
  return `/api/shared-folders/${encodeURIComponent(location)}/upload`;
}

export function workspaceMkdirUrl(location: "workspace" | string): string | null {
  if (location === "workspace") return `/api/workspace/mkdir`;
  if (isAgentLocation(location)) return `/api/agents/${encodeURIComponent(agentSlug(location))}/workspace/mkdir`;
  if (isProjectLocation(location)) return `/api/projects/${encodeURIComponent(projectSlug(location))}/mkdir`;
  return null;
}

export function workspaceDeleteUrl(location: "workspace" | string, path: string): string | null {
  const encoded = encodeURIComponent(path);
  if (location === "workspace") return `/api/workspace/files/${encoded}`;
  if (isPhotosLocation(location)) return `/api/photos/files/${encoded}`;
  if (isAgentLocation(location)) return `/api/agents/${encodeURIComponent(agentSlug(location))}/workspace/files/${encoded}`;
  if (isProjectLocation(location)) return `/api/projects/${encodeURIComponent(projectSlug(location))}/files/${encoded}`;
  return null;
}

export function workspaceCopyUrl(location: "workspace" | string): string | null {
  if (location === "workspace") return `/api/workspace/copy`;
  return null;
}

export function workspaceRenameUrl(location: "workspace" | string): string | null {
  if (location === "workspace") return `/api/workspace/rename`;
  return null;
}

export function workspaceStatsUrl(location: "workspace" | string): string | null {
  if (location === "workspace") return `/api/workspace/stats`;
  if (isAgentLocation(location)) return `/api/agents/${encodeURIComponent(agentSlug(location))}/workspace/stats`;
  if (isProjectLocation(location)) return `/api/projects/${encodeURIComponent(projectSlug(location))}/stats`;
  return null;
}

export function splitNameExt(name: string): { base: string; ext: string } {
  const dot = name.lastIndexOf(".");
  if (dot <= 0) return { base: name, ext: "" };
  return { base: name.slice(0, dot), ext: name.slice(dot) };
}

export function nextCopyName(name: string, taken: Set<string>): string {
  const { base, ext } = splitNameExt(name);
  let candidate = `${base} copy${ext}`;
  let n = 2;
  while (taken.has(candidate)) {
    candidate = `${base} copy ${n}${ext}`;
    n += 1;
  }
  return candidate;
}

export function getFileIcon(name: string, isDir: boolean) {
  if (isDir) return Folder;
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  return EXT_ICONS[ext] ?? File;
}
