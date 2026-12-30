import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FilesApp } from "./FilesApp";
import { useFileActions } from "./files/use-file-actions";
import { useTrash, type TrashSource } from "./files/use-trash";

type Answer = { status?: number; body?: unknown };
type Route = (method: string, url: string) => Answer | Promise<Answer> | undefined;

const FILE = { name: "notes.txt", path: "notes.txt", is_dir: false, size: 12, modified: 1700000000 };

function server(route: Route) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: unknown, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const url = String(input);
    calls.push(`${method} ${url}`);
    const { status = 200, body = [] } = (await route(method, url)) ?? {};
    return {
      ok: status < 400, status, headers: { get: () => "application/json" },
      json: async () => body, text: async () => JSON.stringify(body),
    };
  }));
  return calls;
}

function later() {
  let answer!: (a: Answer) => void;
  const promise = new Promise<Answer>((r) => { answer = r; });
  return { promise, answer };
}

describe("FilesApp when the controller refuses or answers late", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", class { close() {} addEventListener() {} });
  });
  afterEach(() => { vi.unstubAllGlobals(); });

  it("keeps the question open with the reason, and closes it when the second try works", async () => {
    let refuse = true;
    server((method, url) => {
      if (method === "DELETE") return refuse ? { status: 409, body: { error: "The file is in use." } } : { body: { ok: true } };
      if (url.startsWith("/api/workspace/files")) return { body: [FILE] };
    });
    render(<FilesApp windowId="w1" />);
    fireEvent.contextMenu(await screen.findByText("notes.txt"));
    fireEvent.click(await screen.findByRole("menuitem", { name: /delete/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The file is in use.");
    expect(dialog).toBeInTheDocument();
    refuse = false;
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("still says that an upload stopped after the list was read again", async () => {
    let uploads = 0;
    const calls = server((method, url) => {
      if (method === "POST" && url.includes("upload")) return ++uploads === 1 ? { body: { ok: true } } : { status: 507, body: { error: "The disk is full." } };
      if (url.startsWith("/api/workspace/files")) return { body: [FILE] };
    });
    render(<FilesApp windowId="w1" />);
    await screen.findByText("notes.txt");
    const lists = () => calls.filter((c) => c.startsWith("GET /api/workspace/files")).length;
    const before = lists();
    fireEvent.change(screen.getByLabelText("File upload input"), { target: { files: [new File(["a"], "a.txt"), new File(["b"], "b.txt")] } });
    await waitFor(() => expect(lists()).toBeGreaterThan(before));
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    expect(uploads).toBe(2);
    expect(screen.getByText(/Not everything was uploaded\. .*The disk is full\./)).toBeInTheDocument();
  });

  it("says nothing about a bin in a folder the person went to meanwhile", async () => {
    const slow = later();
    server((method) => (method === "DELETE" ? slow.promise : undefined));
    const setNotice = vi.fn();
    let shown = "agent:anna";
    const { result } = renderHook(() => useFileActions({
      location: "agent:anna", currentPath: "", files: [], clipboard: null, setClipboard: vi.fn(), setError: vi.fn(),
      setUploading: vi.fn(), setDragging: vi.fn(), setConfirmAction: vi.fn(), setNotice, fetchFiles: async () => {},
      isShown: (location) => location === shown,
    }));
    const first = result.current.handleDelete("a.txt");
    shown = "agent:ben";
    slow.answer({ body: { ok: true } });
    expect(await first).toBeNull();
    expect(setNotice).not.toHaveBeenCalled();
    shown = "agent:anna";
    expect(await result.current.handleDelete("b.txt")).toBeNull();
    expect(setNotice).toHaveBeenCalledTimes(1);
  });

  it("does not put one agent's deleted files into the bin of another", async () => {
    const slow = later();
    const row = (id: string) => ({ id, original_path: `${id}.txt`, deleted_at: "2026-12-30T10:00:00Z" });
    const calls = server((method, url) => {
      if (method === "POST") return slow.promise;
      if (url === "/api/agents/anna/workspace/trash") return { body: { items: [row("anna-file")] } };
      if (url === "/api/agents/ben/workspace/trash") return { body: { items: [row("ben-file")] } };
      return { body: { items: [] } };
    });
    const agent = (key: string): TrashSource => ({ kind: "agent", key, label: key });
    const { result } = renderHook(() => useTrash((n) => n));
    act(() => result.current.open(agent("anna")));
    await waitFor(() => expect(result.current.groups[0]?.items[0]?.id).toBe("anna-file"));
    let restored!: Promise<unknown>;
    act(() => { restored = result.current.restore(result.current.groups[0], result.current.groups[0].items[0]); });
    act(() => result.current.open(agent("ben")));
    await waitFor(() => expect(result.current.groups[0]?.items[0]?.id).toBe("ben-file"));
    await act(async () => { slow.answer({ body: { ok: true } }); await restored; });
    expect(result.current.groups[0].items[0].id).toBe("ben-file");
    expect(calls.filter((c) => c === "GET /api/agents/anna/workspace/trash")).toHaveLength(1);
  });

  it("says on the page why something was not restored", async () => {
    server((method, url) => {
      if (method === "POST") return { status: 409, body: { error: "A file with this name is there already." } };
      if (url === "/api/workspace/trash") return { body: { items: [{ id: "1", original_path: "a.txt", deleted_at: "2026-12-30T10:00:00Z" }] } };
      return { body: { items: [] } };
    });
    const { result } = renderHook(() => useTrash((n) => n));
    act(() => result.current.open(null));
    await waitFor(() => expect(result.current.groups).toHaveLength(1));
    await act(async () => { await result.current.restore(result.current.groups[0], result.current.groups[0].items[0]); });
    expect(result.current.errors).toEqual(["Not restored. A file with this name is there already."]);
  });
});
