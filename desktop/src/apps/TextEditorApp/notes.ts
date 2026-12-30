export interface Note {
  id: string;
  content: string;
  updatedAt: number;
}

export const STORAGE_KEY = "tinyagentos-notes";

export function loadNotes(): Note[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw) as Note[];
  } catch {
    /* ignore */
  }
  return [];
}

export function saveNotesToStorage(notes: Note[]): boolean {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(notes));
    return true;
  } catch {
    return false;
  }
}

export function noteTitle(content: string): string {
  const first = content.split("\n").find((l) => l.trim().length > 0);
  if (!first) return "Untitled";
  const title = first.replace(/^#+\s*/, "");
  if (!title) return "Untitled";
  return title.length > 40 ? title.slice(0, 40) + "…" : title;
}

export function notePreview(content: string): string {
  const lines = content.split("\n").filter((l) => l.trim().length > 0);
  let text = (lines[1] || "").trim();
  // Keep the readable text of links and images, drop the urls.
  text = text.replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1");
  text = text.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1");
  // Marks at the start of the line: quote, heading, list.
  text = text.replace(/^(?:>\s*)+/, "").replace(/^#{1,6}\s+/, "").replace(/^(?:[-+*]|\d+\.)\s+/, "");
  // Marks in pairs around words; a single sign (C#, my_file, 2 * 3) stays.
  text = text.replace(/`([^`]+)`/g, "$1");
  for (let i = 0; i < 2; i += 1) text = text.replace(/(^|[^\w*~])(\*\*|__|~~|\*|_)(?=\S)(.+?)(?<=\S)\2(?!\w)/g, "$1$3");
  text = text.replace(/\s+/g, " ").trim();
  return text.slice(0, 60);
}

export function wordCount(content: string): number {
  return content.split(/\s+/).filter(Boolean).length;
}

export function saveToUserMemory(note: Note) {
  if (!note.content || !note.content.trim()) return;
  const title = noteTitle(note.content);
  fetch("/api/user-memory/save", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      content: note.content,
      title,
      collection: "notes",
      metadata: { noteId: note.id, updatedAt: note.updatedAt },
    }),
  }).catch(() => {});
}
