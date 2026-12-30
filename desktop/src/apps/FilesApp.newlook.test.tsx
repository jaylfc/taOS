import { render, screen, act, fireEvent, waitFor, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { FilesApp } from "./FilesApp";
import { useFileActions } from "./files/use-file-actions";
import { renderHook } from "@testing-library/react";

type ListingEntry = {
  name: string;
  path: string;
  is_dir: boolean;
  size: number;
  modified: number;
};

function jsonResponse(body: unknown, ok = true, status = 200) {
  return Promise.resolve({
    ok,
    status,
    headers: { get: () => "application/json" },
    json: () => Promise.resolve(body),
    text: () => Promise.resolve(typeof body === "string" ? body : JSON.stringify(body)),
  });
}

function stubFetch(opts?: {
  files?: ListingEntry[];
  trash?: { id: string; name: string; original_path: string; is_dir: boolean; deleted_at: string }[];
  recycle?: { id: string; agent_name: string; original_path: string; deleted_at: string }[];
  photosTrash?: { id: string; original_path: string; deleted_at: string }[];
}) {
  const urls: string[] = [];
  const files = opts?.files ?? [];
  const fetchMock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    const key = String(url);
    urls.push(`${init?.method ?? "GET"} ${key}`);
    if (key.startsWith("/api/files/locations")) return jsonResponse([]);
    if (key === "/api/shared-folders") return jsonResponse([]);
    if (key === "/api/agents") return jsonResponse([]);
    if (key.startsWith("/api/workspace/stats")) return jsonResponse({ total_files: 2, total_size: 1024 });
    if (key.startsWith("/api/workspace/files")) return jsonResponse(files);
    if (key === "/api/workspace/trash") {
      if ((init?.method ?? "GET") === "DELETE") return jsonResponse({ ok: true });
      return jsonResponse({ items: opts?.trash ?? [] });
    }
    if (key.startsWith("/api/workspace/trash/") && key.endsWith("/restore"))
      return jsonResponse({ ok: true });
    if (key.startsWith("/api/workspace/trash/")) return jsonResponse({ ok: true });
    if (key === "/api/recycle") return jsonResponse({ items: opts?.recycle ?? [], status: "ok" });
    if (key === "/api/photos/trash") return jsonResponse({ items: opts?.photosTrash ?? [] });
    if (key.startsWith("/api/workspace/files/") && (init?.method ?? "GET") === "DELETE")
      return jsonResponse({ ok: true });
    return jsonResponse([]);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { urls, fetchMock };
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });
}

const fileEntry: ListingEntry = {
  name: "notes.txt",
  path: "notes.txt",
  is_dir: false,
  size: 12,
  modified: 1700000000,
};

describe("FilesApp new look", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "EventSource",
      class {
        onmessage: unknown = null;
        onerror: unknown = null;
        close() {}
        addEventListener() {}
        removeEventListener() {}
      },
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("asks before deleting a file and says it goes to the bin", async () => {
    const { urls } = stubFetch({ files: [fileEntry] });
    render(<FilesApp windowId="w1" />);
    await flush();

    fireEvent.click(screen.getByLabelText("Delete notes.txt"));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toMatch(/recycle bin|bin/i);
    expect(dialog.textContent).toMatch(/notes\.txt/);

    fireEvent.click(within(dialog).getByRole("button", { name: /^delete$/i }));
    await flush();

    expect(urls.some((u) => u.startsWith("DELETE /api/workspace/files/"))).toBe(true);
  });

  it("asks before permanently deleting a trashed item and says it cannot be undone", async () => {
    const trash = [{ id: "t1", name: "old.txt", original_path: "old.txt", is_dir: false, deleted_at: new Date().toISOString() }];
    stubFetch({ trash });
    render(<FilesApp windowId="w1" />);
    await flush();

    await act(async () => {
      fireEvent.click(screen.getByLabelText("Recycle Bin"));
      await Promise.resolve();
      await Promise.resolve();
    });
    await flush();

    fireEvent.click(await screen.findByLabelText("Permanently delete old.txt"));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toMatch(/cannot be undone/i);
    expect(dialog.textContent).toMatch(/old\.txt/);

    fireEvent.keyDown(document, { key: "Escape" });
    await flush();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("asks before emptying the bin and says how many items", async () => {
    const trash = [
      { id: "t1", name: "a.txt", original_path: "a.txt", is_dir: false, deleted_at: new Date().toISOString() },
      { id: "t2", name: "b.txt", original_path: "b.txt", is_dir: false, deleted_at: new Date().toISOString() },
    ];
    stubFetch({ trash });
    render(<FilesApp windowId="w1" />);
    await flush();

    await act(async () => {
      fireEvent.click(screen.getByLabelText("Recycle Bin"));
      await Promise.resolve();
      await Promise.resolve();
    });
    await flush();

    fireEvent.click(screen.getByRole("button", { name: /empty trash/i }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toMatch(/2/);
    expect(dialog.textContent).toMatch(/cannot be undone/i);
  });

  it("does not ask the server in a loop when idle", async () => {
    vi.useFakeTimers();
    const { urls } = stubFetch({ files: [fileEntry] });
    render(<FilesApp windowId="w1" />);
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    const countAfterLoad = urls.filter((u) => u.includes("/api/workspace/files")).length;
    await act(async () => {
      vi.advanceTimersByTime(5000);
      await Promise.resolve();
      await Promise.resolve();
    });
    const countLater = urls.filter((u) => u.includes("/api/workspace/files")).length;
    expect(countLater).toBe(countAfterLoad);
    vi.useRealTimers();
  });

  it("does not offer Rename for agent workspace files", async () => {
    const urls: string[] = [];
    vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string, init?: RequestInit) => {
      const key = String(url);
      urls.push(`${init?.method ?? "GET"} ${key}`);
      if (key.startsWith("/api/files/locations")) return jsonResponse([]);
      if (key === "/api/shared-folders") return jsonResponse([]);
      if (key === "/api/agents") return jsonResponse([{ name: "a1", display_name: "Agent One" }]);
      if (key.startsWith("/api/agents/a1/workspace/stats")) return jsonResponse({ total_files: 1, total_size: 10 });
      if (key.startsWith("/api/agents/a1/workspace/files")) return jsonResponse([fileEntry]);
      if (key === "/api/workspace/trash") return jsonResponse({ items: [] });
      if (key === "/api/recycle") return jsonResponse({ items: [], status: "ok" });
      if (key === "/api/photos/trash") return jsonResponse({ items: [] });
      if (key.startsWith("/api/workspace/stats")) return jsonResponse({ total_files: 0, total_size: 0 });
      if (key.startsWith("/api/workspace/files")) return jsonResponse([]);
      return jsonResponse([]);
    }));
    render(<FilesApp windowId="w1" />);
    await flush();
    fireEvent.click(screen.getByRole("button", { name: "Agent One" }));
    await flush();
    fireEvent.contextMenu(screen.getByLabelText("File notes.txt"));
    const rename = await screen.findByRole("menuitem", { name: "Rename" });
    expect((rename as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(rename);
    await flush();
    expect(urls.some((u) => u.includes("/rename"))).toBe(false);
  });

  it("shows a Try again action when loading files fails", async () => {
    let calls = 0;
    vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => {
      const key = String(url);
      if (key.startsWith("/api/files/locations")) return jsonResponse([]);
      if (key === "/api/shared-folders") return jsonResponse([]);
      if (key === "/api/agents") return jsonResponse([]);
      if (key.startsWith("/api/workspace/stats")) return jsonResponse({ total_files: 0, total_size: 0 });
      if (key.startsWith("/api/workspace/files")) {
        calls++;
        if (calls === 1) return jsonResponse("boom", false, 500);
        return jsonResponse([fileEntry]);
      }
      if (key === "/api/workspace/trash") return jsonResponse({ items: [] });
      if (key === "/api/recycle") return jsonResponse({ items: [], status: "ok" });
      if (key === "/api/photos/trash") return jsonResponse({ items: [] });
      return jsonResponse([]);
    }));
    render(<FilesApp windowId="w1" />);
    await flush();
    const tryAgain = await screen.findByRole("button", { name: /try again/i });
    fireEvent.click(tryAgain);
    await flush();
    expect(await screen.findByText("notes.txt")).toBeTruthy();
  });

  it("keeps drag overlay stable across re-renders", async () => {
    let dragging = false;
    const setDragging = (v: boolean) => { dragging = v; };
    const { result, rerender } = renderHook((p: { n: number }) =>
      useFileActions({
        location: "workspace",
        currentPath: "",
        files: [],
        clipboard: null,
        setClipboard: () => {},
        setError: () => {},
        setUploading: () => {},
        setDragging,
        setConfirmAction: () => {},
        setNotice: () => {},
        fetchFiles: async () => {},
        isShown: () => true,
      }), { initialProps: { n: 0 } });

    const enter = { preventDefault() {} } as any;
    const leave = { preventDefault() {} } as any;
    act(() => { result.current.onDragEnter(enter); });
    act(() => { result.current.onDragEnter(enter); });
    expect(dragging).toBe(true);
    rerender({ n: 1 }); // re-render should not reset counter
    act(() => { result.current.onDragLeave(leave); });
    expect(dragging).toBe(true);
    act(() => { result.current.onDragLeave(leave); });
    expect(dragging).toBe(false);
  });
});
