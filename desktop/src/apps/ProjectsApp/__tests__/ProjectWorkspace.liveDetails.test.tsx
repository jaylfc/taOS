import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Project } from "@/lib/projects";
import { projectsApi } from "@/lib/projects";
import { ProjectWorkspace } from "../ProjectWorkspace";

vi.mock("../canvas/CanvasView", () => ({ CanvasView: () => <div /> }));
vi.mock("@/apps/FilesApp", () => ({ FilesApp: () => <div /> }));
vi.mock("@/apps/MessagesApp", () => ({ MessagesApp: () => <div /> }));
vi.mock("../ProjectWorkspacePane", () => ({ ProjectWorkspacePane: () => <div /> }));

const project = {
  id: "p1", slug: "p1", name: "P1", description: "", status: "active", created_by: "u1", created_at: 0, updated_at: 0,
} as Project;

const card = (over: Record<string, unknown> = {}) => ({
  id: "t1", project_id: "p1", parent_task_id: null, title: "Order a cake", body: "", status: "claimed", priority: 1,
  labels: [], assignee_id: null, claimed_by: "bot", status_note: "Writing", status_note_at: 1, ...over,
}) as any;

describe("open card details", () => {
  const realFetch = globalThis.fetch;

  beforeEach(() => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true, json: async () => ({ user: { id: "u1" } }),
    }) as unknown as typeof fetch;
    vi.spyOn(projectsApi.elements, "list").mockResolvedValue([]);
    vi.spyOn(projectsApi.tasks, "listRelationships").mockResolvedValue([]);
    vi.spyOn(projectsApi.tasks, "listComments").mockResolvedValue([]);
    vi.spyOn(projectsApi.tasks, "getContext").mockResolvedValue({
      project: { id: "p1", name: null, description: null }, ancestry: [], blockers: [], is_blocked: false,
    });
    window.history.replaceState(null, "", "/?task=t1");
  });

  afterEach(() => {
    globalThis.fetch = realFetch;
    window.history.replaceState(null, "", "/");
    vi.restoreAllMocks();
  });

  it("are read again when the board hears that the card was released", async () => {
    const heard: ((e: any) => void)[] = [];
    vi.spyOn(projectsApi, "subscribeEvents").mockImplementation((_pid, cb) => {
      heard.push(cb as (e: any) => void);
      return () => {};
    });
    let now = card();
    vi.spyOn(projectsApi.tasks, "list").mockImplementation(async (_pid, status) =>
      !status || status === now.status ? [now] : [],
    );
    await act(async () => {
      render(<ProjectWorkspace project={project} onChanged={() => {}} />);
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "board" }));
    });
    const line = () => screen.getByRole("dialog").querySelector("[data-testid=status-line]");
    await waitFor(() => expect(line()).toHaveTextContent("Writing"));
    now = card({ status: "open", claimed_by: null, status_note: "", status_note_at: null });
    act(() => heard.forEach((cb) => cb({ kind: "task.released", payload: { id: "t1" }, ts: 0 })));
    await waitFor(() => expect(line()).toBeNull());
    expect(screen.getByRole("dialog")).toHaveTextContent("Order a cake");
  });
});
