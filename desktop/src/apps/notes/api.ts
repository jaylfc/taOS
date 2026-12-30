// What the controller answers (tinyagentos/routes/notes.py), read in one place.
import type { NoteDetail, NoteDoc, NoteMember, Version } from "./types";

type Raw = Record<string, unknown>;
const list = (v: unknown): Raw[] => (Array.isArray(v) ? (v as Raw[]) : []);
const text = (v: unknown): string => (typeof v === "string" ? v : "");
const number = (v: unknown): number => (typeof v === "number" ? v : 0);

const at = (id: string, rest = "") => `/api/notes/${encodeURIComponent(id)}${rest}`;
const entryAt = (doc: string, entry: string, rest = "") => at(doc, `/entries/${encodeURIComponent(entry)}${rest}`);

/** Asks the controller; what goes wrong is thrown as words for the page. */
async function ask(url: string, failed: string, init?: RequestInit): Promise<unknown> {
  let res: Response;
  try {
    res = await (init ? fetch(url, init) : fetch(url));
  } catch {
    throw new Error(`${failed} The controller cannot be reached.`);
  }
  if (res.ok) return res.json().catch(() => ({}));
  if (res.status === 403) throw new Error(`${failed} You do not have the right to do this.`);
  if (res.status === 404) {
    const why = text(((await res.json().catch(() => ({}))) as Raw).error);
    throw new Error(why === "person not found" ? `${failed} Nobody here has this username or email.` : `${failed} It is not there any more.`);
  }
  throw new Error(failed);
}

const send = (method: string, body: object): RequestInit => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

const readDoc = (d: Raw): NoteDoc => ({ id: text(d.id), title: text(d.title), updatedAt: number(d.updated_at) });

const readMember = (m: Raw): NoteMember => ({
  type: m.member_type === "agent" ? "agent" : "user",
  id: text(m.member_id),
  name: text(m.name) || text(m.member_id),
  permission: m.permission as NoteMember["permission"],
  action: (m.action ?? null) as NoteMember["action"],
  instruction: text(m.standing_instruction),
});

export async function getNotes(): Promise<NoteDoc[]> {
  return list(await ask("/api/notes", "Could not load notes.")).map(readDoc);
}

export async function createNote(title: string): Promise<NoteDoc> {
  return readDoc((await ask("/api/notes", "Could not create the note.", send("POST", { title }))) as Raw);
}

export async function getNote(id: string): Promise<NoteDetail> {
  const d = (await ask(at(id), "Could not load this note.")) as Raw;
  const owner = text(d.owner_user_id);
  return {
    ...readDoc(d),
    access: (text(d.access) || "viewer") as NoteDetail["access"],
    entries: list(d.entries).map((e) => ({
      id: text(e.id), text: text(e.text), author: text(e.author_name) || text(e.author), createdAt: number(e.created_at),
    })),
    members: list(d.members).map(readMember).filter((m) => m.type === "agent" || m.id !== owner),
  };
}

export const renameNote = (id: string, title: string) => ask(at(id), "Could not rename the note.", send("PATCH", { title }));

export const addEntry = (id: string, words: string) => ask(at(id, "/entries"), "Could not add the entry.", send("POST", { text: words }));

export const editEntry = (id: string, entry: string, words: string) =>
  ask(entryAt(id, entry, "/text"), "Could not save the change.", send("PATCH", { text: words }));

export const deleteEntry = (id: string, entry: string) =>
  ask(entryAt(id, entry), "Could not delete the entry.", { method: "DELETE" });

export async function getVersions(id: string, entry: string): Promise<Version[]> {
  return list(await ask(entryAt(id, entry, "/history"), "Could not load the history."))
    .map((v) => ({ index: number(v.rev_index), editor: text(v.editor_name) || text(v.editor_id), createdAt: number(v.created_at) }));
}

export async function getVersionText(id: string, entry: string, index: number): Promise<string> {
  return text(((await ask(entryAt(id, entry, `/at/${index}`), "Could not load this version.")) as Raw).text);
}

export const addMember = (id: string, m: Omit<NoteMember, "name">) =>
  ask(at(id, "/members"), "Could not share the note.", send("POST", {
    member_type: m.type, member_id: m.id, permission: m.permission, action: m.action, standing_instruction: m.instruction,
  }));

export const removeMember = (id: string, m: NoteMember) =>
  ask(at(id, `/members/${m.type}/${encodeURIComponent(m.id)}`), "Could not take the access away.", { method: "DELETE" });

export async function getAgents(): Promise<{ id: string; label: string }[]> {
  return list(await ask("/api/agents", "Could not load the agents."))
    .map((a) => ({ id: text(a.name), label: text(a.display_name) || text(a.name) })).filter((a) => a.id);
}

export const words = (e: unknown): string => (e instanceof Error ? e.message : "Something went wrong.");
