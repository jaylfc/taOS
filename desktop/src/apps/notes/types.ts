export type Permission = "viewer" | "contributor" | "editor";
export type AgentAction = "research" | "plan" | "critique" | "build" | "discuss";

export interface NoteDoc {
  id: string;
  title: string;
  /** Seconds, as the controller counts them. */
  updatedAt: number;
}

export interface NoteEntry {
  id: string;
  text: string;
  /** Who wrote it, as a name. Empty when nobody is known. */
  author: string;
  createdAt: number;
}

export interface NoteMember {
  type: "user" | "agent";
  id: string;
  name: string;
  permission: Permission;
  action: AgentAction | null;
  instruction: string;
}

export interface NoteDetail extends NoteDoc {
  /** What the person looking at it may do. */
  access: Permission | "owner";
  entries: NoteEntry[];
  /** Everybody the note is shared with; its owner is not in here. */
  members: NoteMember[];
}

export interface Version {
  index: number;
  editor: string;
  createdAt: number;
}

export const PERMISSIONS: ReadonlyArray<{ id: Permission; label: string; hint: string }> = [
  { id: "viewer", label: "Viewer", hint: "may read the note" },
  { id: "contributor", label: "Contributor", hint: "may read the note and add entries" },
  { id: "editor", label: "Editor", hint: "may add, change and delete entries" },
];

export const ACTIONS: ReadonlyArray<{ id: AgentAction; label: string }> = [
  { id: "research", label: "Research" },
  { id: "plan", label: "Plan" },
  { id: "critique", label: "Critique" },
  { id: "build", label: "Build" },
  { id: "discuss", label: "Discuss" },
];

export const permissionLabel = (p: Permission) => PERMISSIONS.find((x) => x.id === p)?.label ?? p;
export const noteTitle = (n: { title: string }) => n.title.trim() || "Untitled note";

export function when(seconds: number): string {
  const mins = Math.floor((Date.now() / 1000 - seconds) / 60);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  if (mins < 24 * 60) return `${Math.floor(mins / 60)} h ago`;
  if (mins < 7 * 24 * 60) return `${Math.floor(mins / 1440)} d ago`;
  return new Date(seconds * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}
