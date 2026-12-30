import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mobile = vi.hoisted(() => ({ on: false }));
vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => mobile.on }));

import { NotesApp } from "../NotesApp";

const ago = (minutes: number) => Date.now() / 1000 - minutes * 60;

/** Rows as tinyagentos/routes/notes.py sends them: times in seconds, ids with names beside them. */
const doc = (id: string, title: string, over: object = {}) => ({
  id, owner_user_id: "u-ada", kind: "note", title, created_at: ago(500), updated_at: ago(5), archived_at: null, ...over,
});
const entry = (id: string, text: string) => ({ id, doc_id: "d1", text, done: false, author: "u-ada", author_name: "Ada", created_at: ago(120) });
const member = (member_type: string, member_id: string, name: string, over: object = {}) => ({
  doc_id: "d1", member_type, member_id, name, permission: "contributor", action: null, standing_instruction: "", created_at: ago(9), ...over,
});

const start = () => ({
  docs: [doc("d1", "Kitchen"), doc("d2", "Holiday", { updated_at: ago(60 * 50) })],
  access: "owner",
  entries: { d1: [entry("e1", "Buy milk"), entry("e2", "Call Bob")], d2: [] } as Record<string, object[]>,
  members: [member("user", "u-ada", "Ada"), member("agent", "scout", "scout", { action: "research", standing_instruction: "Be brief" })],
  fail: {} as Record<string, number>,
  offline: false,
});
let world = start();
let sent: { method: string; url: string; body: unknown }[] = [];

function answer(url: string, init?: RequestInit) {
  const method = init?.method ?? "GET";
  if (world.offline) return Promise.reject(new TypeError("Failed to fetch"));
  const body = init?.body ? JSON.parse(String(init.body)) : undefined;
  if (method !== "GET") sent.push({ method, url, body });
  const status = world.fail[`${method} ${url}`];
  const reply = (b: unknown) => Promise.resolve({ ok: !status, status: status ?? 200, json: () => Promise.resolve(b) });
  if (status) return reply({ error: status === 404 ? "person not found" : "x" });
  if (url === "/api/notes") {
    if (method === "GET") return reply(world.docs);
    world.docs = [doc("d3", body.title), ...world.docs];
    world.entries.d3 = [];
    return reply({ ...world.docs[0], entries: [], members: [] });
  }
  if (url === "/api/agents") return reply([{ name: "scout", display_name: "Scout" }, { name: "writer", display_name: "Writer" }]);
  const [, id = "", rest = ""] = /^\/api\/notes\/([^/]+)(.*)$/.exec(url) ?? [];
  if (rest === "" && method === "GET") {
    return reply({ ...world.docs.find((d) => d.id === id), access: world.access, entries: world.entries[id], members: world.members });
  }
  if (rest === "" && method === "PATCH") world.docs = world.docs.map((d) => (d.id === id ? { ...d, title: body.title } : d));
  if (rest === "/entries") world.entries[id] = [...world.entries[id]!, entry("e9", body.text)];
  if (rest === "/entries/e1/text") world.entries[id] = [entry("e1", body.text), entry("e2", "Call Bob")];
  if (rest === "/entries/e1" && method === "DELETE") world.entries[id] = [entry("e2", "Call Bob")];
  if (rest === "/entries/e1/history") {
    return reply([0, 1].map((i) => ({ rev_index: i, editor_id: "u-ada", editor_type: "user", editor_name: "Ada", op: i ? "edit" : "create", created_at: ago(90 - i) })));
  }
  if (rest === "/entries/e1/at/0") return reply({ text: "Buy bread", diff: null });
  if (rest === "/members" && method === "POST") world.members = [...world.members, member(body.member_type, "u-bob", "Bob")];
  return reply(rest === "/members" ? world.members : { ok: true });
}

const open = async (title = "Kitchen") => {
  render(<NotesApp windowId="w" />);
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${title}`) }));
};
const share = async () => {
  await open();
  fireEvent.click(await screen.findByRole("tab", { name: "Shared with 1" }));
};
const field = (name: string) => screen.getByLabelText(name) as HTMLTextAreaElement;

beforeEach(() => {
  world = start();
  sent = [];
  mobile.on = false;
  vi.stubGlobal("fetch", vi.fn(answer));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("Notes: the list", () => {
  it("shows every note with the time of its last change", async () => {
    render(<NotesApp windowId="w" />);
    expect(await screen.findByRole("button", { name: "Kitchen, 5 min ago" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Holiday, 2 d ago" })).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox", { name: "Search Notes" }), { target: { value: "holi" } });
    expect(screen.queryByRole("button", { name: /^Kitchen/ })).toBeNull();
  });

  it("makes a note and opens it", async () => {
    render(<NotesApp windowId="w" />);
    fireEvent.click(await screen.findByRole("button", { name: "New note" }));
    fireEvent.change(field("Note title"), { target: { value: " Garden " } });
    fireEvent.keyDown(field("Note title"), { key: "Enter" });
    expect(await screen.findByRole("heading", { name: "Garden" })).toBeTruthy();
    expect(sent).toEqual([{ method: "POST", url: "/api/notes", body: { title: "Garden" } }]);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says when there is none, and when the list cannot be loaded", async () => {
    world.offline = true;
    render(<NotesApp windowId="w" />);
    expect((await screen.findByRole("alert")).textContent).toBe("Could not load notes. The controller cannot be reached.");
    expect(screen.queryByText(/No notes yet/)).toBeNull();
    world.offline = false;
    world.docs = [];
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/No notes yet/)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("asks once and not again by itself", async () => {
    vi.useFakeTimers();
    render(<NotesApp windowId="w" />);
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
    expect(vi.mocked(fetch).mock.calls.filter(([url]) => url === "/api/notes")).toHaveLength(1);
  });

  it("is list, then page, then back on a phone", async () => {
    mobile.on = true;
    await open();
    expect(await screen.findByText("Buy milk")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Holiday/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Back to notes" }));
    expect(screen.getByRole("button", { name: /^Holiday/ })).toBeTruthy();
  });
});

describe("Notes: entries", () => {
  it("shows who wrote an entry and when, and adds one", async () => {
    await open();
    expect(await screen.findAllByText("Ada, 2 h ago")).toHaveLength(2);
    fireEvent.change(field("New entry"), { target: { value: "Water plants " } });
    fireEvent.keyDown(field("New entry"), { key: "Enter", ctrlKey: true });
    expect(await screen.findByText("Water plants")).toBeTruthy();
    expect(sent).toEqual([{ method: "POST", url: "/api/notes/d1/entries", body: { text: "Water plants" } }]);
    expect(field("New entry").value).toBe("");
  });

  it("keeps the words when an entry could not be added", async () => {
    world.fail["POST /api/notes/d1/entries"] = 500;
    await open();
    await screen.findByText("Buy milk");
    fireEvent.change(field("New entry"), { target: { value: "Water plants" } });
    fireEvent.click(screen.getByRole("button", { name: "Add entry" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Could not add the entry.");
    expect(field("New entry").value).toBe("Water plants");
  });

  it("keeps what is not saved yet when another note is opened", async () => {
    await open();
    await screen.findByText("Buy milk");
    fireEvent.change(field("New entry"), { target: { value: "half a thought" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Edit entry" })[0]!);
    fireEvent.change(field("Entry text"), { target: { value: "Buy oat" } });
    fireEvent.click(screen.getByRole("button", { name: /^Holiday/ }));
    expect(await screen.findByText("Nothing is written here yet.")).toBeTruthy();
    expect(field("New entry").value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: /^Kitchen/ }));
    await screen.findByText("Call Bob");
    expect(field("New entry").value).toBe("half a thought");
    expect(field("Entry text").value).toBe("Buy oat");
  });

  it("keeps a newer new-entry draft when an earlier add finishes late", async () => {
    let resolveAdd!: (v: unknown) => void;
    const add = new Promise((r) => { resolveAdd = r; });
    const real = vi.mocked(fetch).getMockImplementation()!;
    vi.mocked(fetch).mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/api/notes/d1/entries" && init?.method === "POST") return add as Promise<Response>;
      return real(url, init);
    });
    await open();
    await screen.findByText("Buy milk");
    fireEvent.change(field("New entry"), { target: { value: "first" } });
    fireEvent.click(screen.getByRole("button", { name: "Add entry" }));
    fireEvent.click(screen.getByRole("button", { name: /^Holiday/ }));
    await screen.findByText("Nothing is written here yet.");
    fireEvent.click(screen.getByRole("button", { name: /^Kitchen/ }));
    await screen.findByText("Buy milk");
    fireEvent.change(field("New entry"), { target: { value: "second" } });
    await act(async () => { resolveAdd({ ok: true, status: 200, json: () => Promise.resolve(entry("e9", "first")) }); });
    await act(async () => {});
    expect(field("New entry").value).toBe("second");
  });

  it("keeps a newer edit draft when an earlier save finishes late", async () => {
    let resolveSave!: (v: unknown) => void;
    const save = new Promise((r) => { resolveSave = r; });
    const real = vi.mocked(fetch).getMockImplementation()!;
    vi.mocked(fetch).mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/api/notes/d1/entries/e1/text" && init?.method === "PATCH") return save as Promise<Response>;
      return real(url, init);
    });
    await open();
    await screen.findByText("Buy milk");
    fireEvent.click(screen.getAllByRole("button", { name: "Edit entry" })[0]!);
    fireEvent.change(field("Entry text"), { target: { value: "first" } });
    fireEvent.click(screen.getByRole("button", { name: "Save edit" }));
    fireEvent.click(screen.getByRole("button", { name: /^Holiday/ }));
    await screen.findByText("Nothing is written here yet.");
    fireEvent.click(screen.getByRole("button", { name: /^Kitchen/ }));
    await screen.findByLabelText("Entry text");
    fireEvent.change(field("Entry text"), { target: { value: "second" } });
    await act(async () => { resolveSave({ ok: true, status: 200, json: () => Promise.resolve(entry("e1", "first")) }); });
    await act(async () => {});
    expect(field("Entry text").value).toBe("second");
  });

  it("changes an entry, and leaves it open when that failed", async () => {
    world.fail["PATCH /api/notes/d1/entries/e1/text"] = 500;
    await open();
    await screen.findByText("Buy milk");
    fireEvent.click(screen.getAllByRole("button", { name: "Edit entry" })[0]!);
    fireEvent.change(field("Entry text"), { target: { value: "Buy oat milk" } });
    fireEvent.click(screen.getByRole("button", { name: "Save edit" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Could not save the change.");
    expect(field("Entry text").value).toBe("Buy oat milk");
    world.fail = {};
    fireEvent.click(screen.getByRole("button", { name: "Save edit" }));
    expect(await screen.findByText("Buy oat milk")).toBeTruthy();
    expect(screen.queryByLabelText("Entry text")).toBeNull();
  });

  it("asks before it deletes, and shows what goes", async () => {
    await open();
    fireEvent.contextMenu(await screen.findByText("Buy milk"));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Delete entry" }));
    const d = within(screen.getByRole("dialog", { name: "Delete this entry?" }));
    expect(d.getByText("Buy milk")).toBeTruthy();
    expect(sent).toEqual([]);
    fireEvent.click(d.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByText("Buy milk")).toBeNull());
    expect(sent).toEqual([{ method: "DELETE", url: "/api/notes/d1/entries/e1", body: undefined }]);
  });

  it("shows the earlier versions with their text", async () => {
    await open();
    await screen.findByText("Buy milk");
    fireEvent.click(screen.getAllByRole("button", { name: "Entry history" })[0]!);
    expect(await screen.findByRole("button", { name: /Version 2 \(now\)\s*Ada, 1 h ago/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Version 1/ }));
    expect(await screen.findByText("Buy bread")).toBeTruthy();
  });

  it("offers a reader only what a reader may do", async () => {
    world.access = "viewer";
    await open();
    expect(await screen.findByText("You can read this note, but not write in it.")).toBeTruthy();
    for (const name of ["Edit entry", "Delete entry", "Rename note"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.getAllByRole("button", { name: "Entry history" })).toHaveLength(2);
    fireEvent.click(screen.getByRole("tab", { name: "Shared with 1" }));
    expect(screen.queryByRole("button", { name: "Share" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove scout" })).toBeNull();
  });

  it("says when a note cannot be loaded and tries again", async () => {
    world.fail["GET /api/notes/d1"] = 500;
    await open();
    expect((await screen.findByRole("alert")).textContent).toBe("Could not load this note.");
    world.fail = {};
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Buy milk")).toBeTruthy();
  });

  it("renames a note, also in the list", async () => {
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "Rename note" }));
    fireEvent.change(field("Note title"), { target: { value: "Pantry" } });
    fireEvent.click(screen.getByRole("button", { name: "Rename" }));
    expect(await screen.findByRole("heading", { name: "Pantry" })).toBeTruthy();
    expect(await screen.findByRole("button", { name: /^Pantry/ })).toBeTruthy();
  });
});

describe("Notes: sharing", () => {
  it("shows with whom a note is shared, without its owner", async () => {
    await share();
    expect(screen.getByText("scout")).toBeTruthy();
    expect(screen.getByText("Agent, Contributor, Research")).toBeTruthy();
    expect(screen.getByText("Be brief")).toBeTruthy();
    expect(screen.queryByText("Ada")).toBeNull();
  });

  it("shares with a person, in the form the controller takes", async () => {
    await share();
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    const d = within(screen.getByRole("dialog", { name: "Share note" }));
    fireEvent.change(d.getByLabelText("Username or email"), { target: { value: "bob@example.com " } });
    fireEvent.click(d.getByRole("button", { name: "Editor" }));
    fireEvent.click(d.getByRole("button", { name: "Share" }));
    expect(await screen.findByText("Bob")).toBeTruthy();
    expect(sent).toEqual([{ method: "POST", url: "/api/notes/d1/members",
      body: { member_type: "user", member_id: "bob@example.com", permission: "editor", action: null, standing_instruction: "" } }]);
  });

  it("sends only one share while the first save is still pending", async () => {
    let resolveShare!: (v: unknown) => void;
    const shareReq = new Promise((r) => { resolveShare = r; });
    const real = vi.mocked(fetch).getMockImplementation()!;
    vi.mocked(fetch).mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/api/notes/d1/members" && init?.method === "POST") return shareReq as Promise<Response>;
      return real(url, init);
    });
    await share();
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    const d = within(screen.getByRole("dialog", { name: "Share note" }));
    const input = d.getByLabelText("Username or email");
    fireEvent.change(input, { target: { value: "bob@example.com" } });
    fireEvent.click(d.getByRole("button", { name: "Share" }));
    const posts = () => vi.mocked(fetch).mock.calls.filter(([url, init]) => url === "/api/notes/d1/members" && (init as RequestInit | undefined)?.method === "POST");
    expect(posts()).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    expect(posts()).toHaveLength(1);
    await act(async () => { resolveShare({ ok: true, status: 200, json: () => Promise.resolve(world.members) }); });
  });

  it("says when nobody has this name", async () => {
    world.fail["POST /api/notes/d1/members"] = 404;
    await share();
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    const d = within(screen.getByRole("dialog"));
    fireEvent.change(d.getByLabelText("Username or email"), { target: { value: "bbo" } });
    fireEvent.click(d.getByRole("button", { name: "Share" }));
    expect((await d.findByRole("alert")).textContent).toBe("Could not share the note. Nobody here has this username or email.");
  });

  it("shares with an agent that has no access yet, with its task", async () => {
    await share();
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    const d = within(screen.getByRole("dialog"));
    fireEvent.click(d.getByRole("button", { name: "An agent" }));
    fireEvent.click(await d.findByRole("button", { name: "Writer" }));
    expect(d.queryByRole("button", { name: "Scout" })).toBeNull();
    fireEvent.click(d.getByRole("button", { name: "Plan" }));
    fireEvent.change(d.getByLabelText("What the agent should do (optional)"), { target: { value: "Weekly" } });
    fireEvent.click(d.getByRole("button", { name: "Share" }));
    await waitFor(() => expect(sent[0]?.body).toEqual(
      { member_type: "agent", member_id: "writer", permission: "viewer", action: "plan", standing_instruction: "Weekly" }));
  });

  it("asks before it takes an access away", async () => {
    await share();
    fireEvent.click(screen.getByRole("button", { name: "Remove scout" }));
    expect(sent).toEqual([]);
    fireEvent.click(within(screen.getByRole("dialog", { name: "Remove scout?" })).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(sent).toEqual([{ method: "DELETE", url: "/api/notes/d1/members/agent/scout", body: undefined }]));
  });
});
