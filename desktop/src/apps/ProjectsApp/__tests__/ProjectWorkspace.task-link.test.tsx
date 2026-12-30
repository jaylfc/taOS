import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Project } from "@/lib/projects";
import { ProjectWorkspace } from "../ProjectWorkspace";

vi.mock("@/lib/projects", () => ({
  projectsApi: {
    elements: { list: () => Promise.resolve([]) },
    members: { list: () => Promise.resolve([]) },
    tasks: { create: vi.fn(), list: () => Promise.resolve([]) },
    subscribeEvents: () => () => {},
  },
}));
vi.mock("../../../hooks/use-is-mobile", () => ({ useIsMobile: () => false }));
vi.mock("../board/ProjectBoard", () => ({ ProjectBoard: () => <div data-testid="board" /> }));
vi.mock("../board/TaskModal", () => ({ TaskModal: (p: { taskId: string }) => <div data-testid="task">{p.taskId}</div> }));
vi.mock("../canvas/CanvasView", () => ({ CanvasView: () => <div /> }));
vi.mock("../ProjectTaskList", () => ({ ProjectTaskList: () => <div /> }));
vi.mock("../ProjectMembers", () => ({ ProjectMembers: () => <div /> }));
vi.mock("../ProjectActivity", () => ({ ProjectActivity: () => <div /> }));
vi.mock("../ProjectDecisions", () => ({ ProjectDecisions: () => <div /> }));
vi.mock("../ProjectRoutines", () => ({ ProjectRoutines: () => <div /> }));
vi.mock("@/apps/FilesApp", () => ({ FilesApp: () => <div /> }));
vi.mock("@/apps/MessagesApp", () => ({ MessagesApp: () => <div /> }));

const project: Project = {
  id: "p1", slug: "p1", name: "P", description: "", status: "active", created_by: "u1", created_at: 0, updated_at: 0,
};

beforeEach(() => {
  window.history.replaceState({}, "", "/");
  vi.stubGlobal("fetch", async (url: unknown) => ({
    ok: true,
    json: async () => (String(url).includes("/auth/me") ? { user: { id: "u1" } } : {}),
  }));
});
afterEach(() => vi.unstubAllGlobals());

describe("ProjectWorkspace: opened from a notification about a task", () => {
  it("shows that task, also when the project is open already", async () => {
    let view!: ReturnType<typeof render>;
    await act(async () => { view = render(<ProjectWorkspace project={project} onChanged={() => {}} />); });
    expect(screen.queryByText("t1")).toBeNull();
    await act(async () => { view.rerender(<ProjectWorkspace project={project} onChanged={() => {}} initialTab="board" taskId="t1" />); });
    expect(screen.getByTestId("board")).toBeInTheDocument();
    expect(screen.getByTestId("task")).toHaveTextContent("t1");
    await act(async () => { view.rerender(<ProjectWorkspace project={project} onChanged={() => {}} initialTab="board" taskId="t2" />); });
    expect(screen.getByTestId("task")).toHaveTextContent("t2");
  });
});
