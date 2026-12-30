import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ProjectTaskList } from "../ProjectsApp/ProjectTaskList";
import { NotesApp } from "../NotesApp";
import { FilesApp } from "../FilesApp";

vi.mock("@/lib/projects", () => ({
  projectsApi: {
    tasks: {
      ready: vi.fn().mockResolvedValue([]),
      list: vi.fn().mockResolvedValue([]),
      create: vi.fn(),
      claim: vi.fn(),
      unclaim: vi.fn(),
      close: vi.fn(),
    },
    list: vi.fn().mockResolvedValue([]),
  },
}));

vi.mock("@/hooks/use-refresh-on-focus", () => ({
  useRefreshOnFocus: () => {},
}));

vi.mock("@/hooks/use-is-mobile", () => ({
  useIsMobile: () => false,
}));

function okJson(body: unknown) {
  return Promise.resolve({
    ok: true,
    status: 200,
    headers: { get: () => "application/json" },
    json: () => Promise.resolve(body),
  });
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

describe("tsk-qadxep: four previously nonexistent backend routes", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("1. ProjectTaskList requests GET /auth/me (not /api/auth/me)", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url === "/auth/me") return okJson({ user: { id: "usr_42" } });
      return okJson({});
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<ProjectTaskList projectId="prj-1" />);
    await flush();

    const urls = fetchMock.mock.calls.map(([u]) => String(u));
    expect(urls).toContain("/auth/me");
    expect(urls).not.toContain("/api/auth/me");
  });

  it("2. NotesApp entry revision lookup requests /api/notes/{doc}/entries/{entry}/at/{index}", async () => {
    const doc = {
      id: "doc-1",
      title: "My Note",
      owner_user_id: "usr_1",
      access: "owner",
      created_at: 1700000000,
      updated_at: 1700000000,
    };
    const entry = {
      id: "ent-1",
      doc_id: "doc-1",
      text: "Hello",
      author_id: "usr_1",
      author_type: "user",
      created_at: 1700000000,
      updated_at: 1700000000,
      rev_count: 2,
    };
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url === "/api/notes") return okJson([doc]);
      if (url === "/api/notes/doc-1") return okJson({ ...doc, entries: [entry], members: [] });
      if (url === "/api/notes/doc-1/entries/ent-1/history") {
        return okJson([
          { rev_index: 0, editor_id: "usr_1", editor_type: "user", editor_name: "Ada", op: "create", created_at: 1700000000 },
          { rev_index: 1, editor_id: "usr_1", editor_type: "user", editor_name: "Ada", op: "edit", created_at: 1700000100 },
        ]);
      }
      if (url === "/api/notes/doc-1/entries/ent-1/at/0") {
        return okJson({ text: "Initial", diff: null });
      }
      return okJson([]);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<NotesApp windowId="w-notes" />);
    await flush();
    fireEvent.click(await screen.findByText("My Note"));
    await flush();
    await waitFor(() => expect(screen.getByText("Hello")).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "Entry history" }));
    await flush();
    await waitFor(() => expect(screen.getByRole("region", { name: "Entry history" })).toBeTruthy());

    fireEvent.click(await screen.findByRole("button", { name: /^Version 1/ }));
    await flush();

    const urls = fetchMock.mock.calls.map(([u]) => String(u));
    expect(urls).toContain("/api/notes/doc-1/entries/ent-1/at/0");
    expect(urls.some((u) => u.includes("/history/at/"))).toBe(false);
  });

  it("3. NotesApp member removal sends DELETE /api/notes/{doc}/members/{member_type}/{member_id}", async () => {
    const doc = {
      id: "doc-1",
      title: "Shared Note",
      owner_user_id: "usr_1",
      access: "owner",
      created_at: 1700000000,
      updated_at: 1700000000,
    };
    const member = {
      doc_id: "doc-1",
      member_id: "agent-alpha",
      member_type: "agent" as const,
      permission: "editor" as const,
      added_at: 1700000000,
    };
    const fetchMock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (url === "/api/notes") return okJson([doc]);
      if (url === "/api/notes/doc-1") return okJson({ ...doc, entries: [], members: [member] });
      if (url === "/api/notes/doc-1/members" && method === "GET") return okJson([member]);
      if (url === "/api/notes/doc-1/members/agent/agent-alpha" && method === "DELETE") {
        return okJson({ status: "removed" });
      }
      return okJson([]);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<NotesApp windowId="w-notes-2" />);
    await flush();
    fireEvent.click(await screen.findByText("Shared Note"));
    await flush();
    fireEvent.click(await screen.findByRole("tab", { name: "Shared with 1" }));
    await flush();
    await waitFor(() => expect(screen.getByText("agent-alpha")).toBeTruthy());

    fireEvent.click(screen.getByLabelText(/remove agent-alpha/i));
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    await flush();

    const delCall = fetchMock.mock.calls.find(
      ([u, init]) =>
        String(u) === "/api/notes/doc-1/members/agent/agent-alpha" &&
        (init?.method ?? "GET").toUpperCase() === "DELETE",
    );
    expect(delCall).toBeTruthy();
  });

  it("4. FilesApp shared-folder files do not offer Open and never request /api/shared-folders/{name}/files/{path}", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url === "/api/shared-folders") {
        return okJson([{ id: "sf-1", name: "team-drop", path: "/shared/team-drop" }]);
      }
      if (url === "/api/shared-folders/team-drop/files") {
        return okJson([
          { name: "photo.png", path: "photo.png", is_dir: false, size: 1234, modified: 1700000000 },
        ]);
      }
      if (url.startsWith("/api/workspace/files")) return okJson([]);
      if (url === "/api/agents") return okJson([]);
      if (url === "/api/workspace/stats") return okJson({ total_size: 0, file_count: 0 });
      return okJson([]);
    });
    vi.stubGlobal("fetch", fetchMock);

    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);
    render(<FilesApp windowId="w-files" />);
    await flush();

    const folderBtn = await screen.findByText("team-drop");
    fireEvent.click(folderBtn);
    await flush();

    const fileBtn = await screen.findByLabelText("File photo.png");
    // No thumbnail img pointing to /api/shared-folders/team-drop/files/photo.png
    const imgs = document.querySelectorAll("img");
    for (const img of imgs) {
      expect(img.getAttribute("src") ?? "").not.toContain("/api/shared-folders/team-drop/files/");
    }

    // Context menu must not offer Open or Download for shared-folder files
    fireEvent.contextMenu(fileBtn);
    await flush();
    expect(screen.queryByRole("menuitem", { name: /^open$/i })).toBeNull();
    expect(screen.queryByRole("menuitem", { name: /^download$/i })).toBeNull();

    // Clicking a shared file shows the unsupported notice and sends no request
    fireEvent.click(fileBtn);
    await flush();
    expect(screen.getByText(/files in shared folders cannot be opened here yet/i)).toBeTruthy();

    // Double-clicking must not call window.open with a nonexistent route
    fireEvent.doubleClick(fileBtn);
    await flush();
    expect(openSpy).not.toHaveBeenCalled();

    const urls = fetchMock.mock.calls.map(([u]) => String(u));
    expect(urls.some((u) => u.includes("/api/shared-folders/team-drop/files/"))).toBe(false);
  });
});
