import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, renderHook, act, waitFor, fireEvent, within } from "@testing-library/react";
import { ProjectBoard } from "../ProjectBoard";
import { TaskModal } from "../TaskModal";
import { dndAction } from "../boardDnd";
import { useBoardData } from "../useBoardData";
import { projectsApi } from "../../../../lib/projects";
import { checkApi } from "../checkApi";

const seed = (over: Record<string, unknown> = {}) => ({
  id: "t1", project_id: "p1", parent_task_id: null, title: "Shop front colours", body: "",
  status: "claimed", priority: 1, labels: [], assignee_id: null, claimed_by: "bot",
  claimed_at: null, closed_at: null, closed_by: null, close_reason: null, element_id: null,
  created_by: "u", created_at: "2026-12-28T00:00:00Z", updated_at: "2026-12-28T00:00:00Z",
  to_check_at: 100,
  ...over,
}) as any;

const cards = (...tasks: any[]) =>
  vi.spyOn(projectsApi.tasks, "list").mockImplementation(async (_p, status) =>
    tasks.filter((t) => !status || t.status === status),
  );

beforeEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  vi.spyOn(projectsApi.elements, "list").mockResolvedValue([]);
  vi.spyOn(projectsApi, "subscribeEvents").mockReturnValue(() => {});
  vi.spyOn(projectsApi.tasks, "listRelationships").mockResolvedValue([]);
  vi.spyOn(projectsApi.tasks, "listComments").mockResolvedValue([]);
  vi.spyOn(projectsApi.tasks, "getContext").mockResolvedValue({
    project: { id: "p1", name: null, description: null }, ancestry: [], blockers: [], is_blocked: false,
  });
});

const column = (name: RegExp) => screen.getByRole("region", { name });

describe("To check", () => {
  it("a waiting card is counted once", async () => {
    cards(seed(), seed({ id: "t2", title: "New price list", to_check_at: null }));
    render(<ProjectBoard projectId="p1" currentUserId="u1" />);
    fireEvent.click(await screen.findByRole("tab", { name: /Kanban/ }));
    await waitFor(() => expect(within(column(/To check/)).getByText("Shop front colours")).toBeInTheDocument());
    expect(within(column(/Claimed/)).queryByText("Shop front colours")).toBeNull();
    expect(within(column(/Claimed/)).getByText("New price list")).toBeInTheDocument();
    expect(screen.getAllByText("Shop front colours")).toHaveLength(1);
  });

  it("has its own lane cell and header count", async () => {
    cards(seed());
    render(<ProjectBoard projectId="p1" currentUserId="u1" />);
    expect(await screen.findByText("To check · 1")).toBeInTheDocument();
    expect(screen.getByText("Claimed · 0")).toBeInTheDocument();
    expect(within(screen.getByTestId("lane-cell-check")).getByText("Shop front colours")).toBeInTheDocument();
  });

  it("has its own pane on the phone", async () => {
    cards(seed());
    vi.stubGlobal("innerWidth", 400);
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }));
    render(<ProjectBoard projectId="p1" currentUserId="u1" />);
    expect(await screen.findByRole("tab", { name: "To check (1)" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Claimed (0)" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText("Shop front colours")).toHaveLength(1));
    vi.unstubAllGlobals();
  });

  it("is in the move menu, reached by keyboard, and calls the route", async () => {
    cards(seed({ to_check_at: null }));
    const mark = vi.spyOn(checkApi, "mark").mockResolvedValue(undefined);
    render(<ProjectBoard projectId="p1" currentUserId="u1" />);
    const card = await screen.findByRole("button", { name: "Shop front colours" });
    fireEvent.keyDown(card, { key: "m" });
    fireEvent.click(within(screen.getByRole("dialog", { name: "Move task" })).getByRole("button", { name: "To check" }));
    await waitFor(() => expect(mark).toHaveBeenCalledWith("p1", "t1"));
  });

  const move = (over: Record<string, unknown>, columnStatus: any) =>
    dndAction({ task: seed(over), target: { columnStatus }, viewMode: "kanban", currentUserId: "u1" });

  it("turns drags into the right calls", () => {
    expect(move({ to_check_at: null }, "check")).toEqual({ calls: [{ kind: "to_check", taskId: "t1" }] });
    expect(move({}, "check")).toEqual({ calls: [] });
    expect(move({}, "claimed")).toEqual({ calls: [{ kind: "send_back", taskId: "t1" }] });
    expect(move({}, "closed")).toEqual({ calls: [{ kind: "close", taskId: "t1", closedBy: "u1" }] });
    expect(move({}, "ready")).toEqual({ calls: [{ kind: "release", taskId: "t1", releaserId: "u1" }] });
    expect(move({ status: "open", to_check_at: null }, "check")).toHaveProperty("blocked");
  });

  it("is sent back with a comment from the card details", async () => {
    cards(seed());
    const back = vi.spyOn(checkApi, "sendBack").mockResolvedValue(undefined);
    render(<TaskModal projectId="p1" taskId="t1" currentUserId="u1" onClose={() => {}} />);
    fireEvent.change(await screen.findByLabelText("What needs changing"), { target: { value: "Wrong blue" } });
    fireEvent.click(screen.getByRole("button", { name: "Send back" }));
    await waitFor(() => expect(back).toHaveBeenCalledWith("p1", "t1", "Wrong blue"));
  });

  it("is marked from the card details", async () => {
    cards(seed({ to_check_at: null }));
    const mark = vi.spyOn(checkApi, "mark").mockResolvedValue(undefined);
    render(<TaskModal projectId="p1" taskId="t1" currentUserId="u1" onClose={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Mark to check" }));
    await waitFor(() => expect(mark).toHaveBeenCalledWith("p1", "t1"));
  });

  it.each(["task.released", "task.claimed", "task.closed", "task.parked", "task.quarantined"])(
    "the board forgets the wait on %s",
    async (kind) => {
      cards(seed());
      const { result } = renderHook(() => useBoardData("p1"));
      await waitFor(() => expect(result.current.tasks.length).toBe(1));
      act(() => result.current.applyEvent({ kind, payload: { id: "t1" }, ts: 0 }));
      expect(result.current.tasks[0].to_check_at).toBeNull();
    },
  );
});
