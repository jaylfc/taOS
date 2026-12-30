import { render, screen, act, fireEvent, within } from "@testing-library/react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { FilesApp } from "./FilesApp";
import { errorSentence } from "./files/files-api";

type Entry = { name: string; path: string; is_dir: boolean; size: number; modified: number };
function jsonResponse(body: unknown, ok = true, status = 200) {
  return Promise.resolve({ ok, status, headers: { get: () => "application/json" }, json: () => Promise.resolve(body), text: () => Promise.resolve(typeof body === "string" ? body : JSON.stringify(body)) });
}
async function flush() { await act(async () => { await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); }); }

function stub(opts: { files?: Entry[]; shared?: any[]; trash?: any[]; scoped?: any[]; agents?: any[]; projects?: any[]; urlSpy?: string[] }) {
  const urls = opts.urlSpy ?? [];
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    const k = String(url); urls.push(`${init?.method ?? "GET"} ${k}`);
    if (k.startsWith("/api/files/locations")) return jsonResponse([]);
    if (k === "/api/shared-folders") return jsonResponse(opts.shared ?? []);
    if (k === "/api/agents") return jsonResponse(opts.agents ?? []);
    if (k.startsWith("/api/workspace/stats")) return jsonResponse({ total_files: 1, total_size: 10 });
    if (k.match(/^\/api\/workspace\/files(\?|$)/)) return jsonResponse(opts.files ?? []);
    if (k.startsWith("/api/shared-folders/")) return jsonResponse(opts.files ?? []);
    if (k.startsWith("/api/agents/") && k.includes("/workspace/files")) return jsonResponse(opts.files ?? []);
    if (k.startsWith("/api/agents/") && k.includes("/workspace/stats")) return jsonResponse({ total_files: 1, total_size: 10 });
    if (k.startsWith("/api/agents/") && k.includes("/workspace/trash")) return jsonResponse({ items: opts.scoped ?? [] });
    if (k.startsWith("/api/projects/") && k.includes("/trash")) return jsonResponse({ items: opts.scoped ?? [] });
    if (k === "/api/workspace/trash") return jsonResponse({ items: opts.trash ?? [] });
    if (k === "/api/recycle") return jsonResponse({ items: [], status: "ok" });
    if (k === "/api/photos/trash") return jsonResponse({ items: [] });
    return jsonResponse([]);
  }));
  vi.stubGlobal("EventSource", class { onmessage=null; onerror=null; close(){} addEventListener(){} removeEventListener(){} });
  return urls;
}

describe("errorSentence", () => {
  it("uses the server's words and never shows raw text", () => {
    expect(errorSentence('{"error":"file not found"}', 404)).toBe("File not found");
    expect(errorSentence('{"detail":[{"loc":["body"]}]}', 422)).toBe("The controller could not do this (422).");
    expect(errorSentence("<html>Bad gateway</html>", 502)).toBe("The controller could not do this (502).");
    expect(errorSentence("", 403)).toBe("You have no access to this.");
  });
});

describe("Files, every day use", () => {
  afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  it("shows upload hint for an empty shared folder that accepts uploads", async () => {
    stub({ shared: [{ id: 1, name: "teamdocs", description: "", agents: [] }], files: [] });
    render(<FilesApp windowId="w1" rootPath="teamdocs" />);
    await flush();
    expect(screen.getByText(/drag files here or click upload/i)).toBeTruthy();
  });

  const pic: Entry = { name: "pic.bin", path: "pic.bin", is_dir: false, size: 10, modified: 1 };
  for (const view of ["Grid view", "List view"]) {
    it(`opens a file by tap, Enter and double click, not by one mouse click (${view})`, async () => {
      const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);
      stub({ files: [pic] });
      render(<FilesApp windowId="w1" />);
      await flush();
      fireEvent.click(screen.getByLabelText(view));
      const btn = screen.getByRole("button", { name: "File pic.bin" });
      fireEvent.pointerDown(btn, { pointerType: "mouse" });
      fireEvent.click(btn, { detail: 1 });
      expect(openSpy).not.toHaveBeenCalled();
      fireEvent.doubleClick(btn, { detail: 2 });
      expect(openSpy).toHaveBeenCalledTimes(1);
      fireEvent.pointerDown(btn, { pointerType: "touch" });
      fireEvent.click(btn, { detail: 1 });
      expect(openSpy).toHaveBeenCalledTimes(2);
      // Enter on a button is a click without a pointer
      fireEvent.keyDown(btn, { key: "Enter" });
      fireEvent.click(btn, { detail: 0 });
      expect(openSpy).toHaveBeenCalledTimes(3);
    });
  }

  it("a late answer of the folder left behind does not fill the new one", async () => {
    let late: (v: unknown) => void = () => {};
    stub({ agents: [{ name: "a1", display_name: "Agent One" }], files: [pic] });
    const usual = globalThis.fetch as unknown as (u: string, i?: RequestInit) => Promise<unknown>;
    vi.stubGlobal("fetch", vi.fn((u: string, i?: RequestInit) =>
      String(u) === "/api/workspace/files" ? new Promise((r) => { late = r; }) : usual(u, i)));
    render(<FilesApp windowId="w1" />);
    await flush();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Agent One" })); });
    await flush();
    expect(screen.getByRole("button", { name: "File pic.bin" })).toBeTruthy();
    late(await jsonResponse([{ ...pic, name: "old.bin", path: "old.bin" }]));
    await flush();
    expect(screen.queryByRole("button", { name: "File old.bin" })).toBeNull();
    expect(screen.getByRole("button", { name: "File pic.bin" })).toBeTruthy();
  });

  it("says where a file of an agent went, and not as an error", async () => {
    stub({ agents: [{ name: "a1", display_name: "Agent One" }], files: [pic] });
    render(<FilesApp windowId="w1" rootPath="agent:a1" />);
    await flush();
    fireEvent.click(screen.getByLabelText("Delete pic.bin"));
    await act(async () => { fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" })); });
    await flush();
    expect(screen.getByRole("status").textContent).toContain("“pic.bin” is in this folder's Recycle Bin.");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("asks for a folder's name in its own dialog and keeps it open with the reason", async () => {
    stub({ files: [] });
    const usual = globalThis.fetch as unknown as (u: string, i?: RequestInit) => Promise<unknown>;
    const sent: string[] = [];
    let refuse = true;
    vi.stubGlobal("fetch", vi.fn((u: string, i?: RequestInit) => {
      if (String(u) !== "/api/workspace/mkdir") return usual(u, i);
      sent.push(String(i?.body));
      return refuse ? jsonResponse({ error: "already exists" }, false, 409) : jsonResponse({ ok: true });
    }));
    render(<FilesApp windowId="w1" />);
    await flush();
    fireEvent.click(screen.getByRole("button", { name: "New folder" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "a/b" } });
    await act(async () => { fireEvent.click(within(dialog).getByRole("button", { name: "Create" })); });
    expect(within(dialog).getByRole("alert").textContent).toContain("cannot contain");
    expect(sent).toEqual([]);
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: " Plans " } });
    await act(async () => { fireEvent.click(within(dialog).getByRole("button", { name: "Create" })); });
    expect(within(dialog).getByRole("alert").textContent).toBe("Already exists");
    refuse = false;
    await act(async () => { fireEvent.click(within(dialog).getByRole("button", { name: "Create" })); });
    expect(sent.at(-1)).toBe(JSON.stringify({ path: "Plans" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("uploads every chosen file and lets the same one be chosen again", async () => {
    const urls = stub({ files: [] });
    render(<FilesApp windowId="w1" />);
    await flush();
    const input = screen.getByLabelText("File upload input") as HTMLInputElement;
    const chosen = [new File(["a"], "a.txt"), new File(["b"], "b.txt")];
    // a browser's list is emptied together with the input
    const live = [...chosen];
    Object.defineProperty(input, "files", { configurable: true, get: () => live });
    Object.defineProperty(input, "value", { configurable: true, get: () => "", set: () => { live.length = 0; } });
    await act(async () => { fireEvent.change(input); });
    await flush();
    await flush();
    expect(urls.filter((u) => u.startsWith("POST /api/workspace/files/upload"))).toHaveLength(2);
    expect(live).toHaveLength(0);
  });

  it("keeps scoped trash group when refreshing the bin", async () => {
    const urls: string[] = [];
    stub({
      agents: [{ name: "a1", display_name: "Agent One" }],
      files: [],
      scoped: [{ id: "s1", name: "old.txt", original_path: "old.txt", is_dir: false, deleted_at: new Date().toISOString() }],
      urlSpy: urls,
    });
    render(<FilesApp windowId="w1" rootPath="agent:a1" />);
    await flush();
    // open recycle bin
    await act(async () => { fireEvent.click(screen.getByLabelText("Recycle Bin")); });
    await flush();
    expect(await screen.findByText("old.txt")).toBeTruthy();
    // refresh
    await act(async () => { fireEvent.click(screen.getByLabelText("Refresh recycle bin")); });
    await flush();
    // scoped trash should still be requested
    const scopedCalls = urls.filter(u => u.includes("/api/agents/a1/workspace/trash"));
    expect(scopedCalls.length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("old.txt")).toBeTruthy();
  });

  it("one bin that fails does not hide the others", async () => {
    stub({ trash: [{ id: "t1", name: "a.md", original_path: "a.md", is_dir: false, deleted_at: new Date().toISOString() }] });
    const usual = globalThis.fetch as unknown as (u: string, i?: RequestInit) => Promise<unknown>;
    vi.stubGlobal("fetch", vi.fn((u: string, i?: RequestInit) =>
      String(u) === "/api/recycle" ? jsonResponse("boom <trace>", false, 500) : usual(u, i)));
    render(<FilesApp windowId="w1" />);
    await flush();
    await act(async () => { fireEvent.click(screen.getByLabelText("Recycle Bin")); });
    await flush();
    expect(screen.getByRole("alert")).toBeTruthy();
    expect(screen.getByText("a.md")).toBeTruthy();
  });

  it("shows file name and original folder separately in trash row", async () => {
    stub({ trash: [{ id: "t1", name: "draft.md", original_path: "Contracts/2026/draft.md", is_dir: false, deleted_at: new Date().toISOString() }] });
    render(<FilesApp windowId="w1" />);
    await flush();
    await act(async () => { fireEvent.click(screen.getByLabelText("Recycle Bin")); });
    await flush();
    expect(screen.getByText("draft.md")).toBeTruthy();
    expect(screen.getByText("Contracts/2026")).toBeTruthy();
  });
});
