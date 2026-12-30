import { readFileSync } from "node:fs";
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
    fireEvent.click(await screen.findByRole("tab", { name: /Columns/ }));
    await waitFor(() => expect(within(column(/To check/)).getByText("Shop front colours")).toBeInTheDocument());
    expect(within(column(/Being worked on/)).queryByText("Shop front colours")).toBeNull();
    expect(within(column(/Being worked on/)).getByText("New price list")).toBeInTheDocument();
    expect(screen.getAllByText("Shop front colours")).toHaveLength(1);
  });

  it("has its own lane cell and header count", async () => {
    cards(seed());
    render(<ProjectBoard projectId="p1" currentUserId="u1" />);
    fireEvent.click(await screen.findByRole("tab", { name: "People" }));
    expect(await screen.findByText("To check · 1")).toBeInTheDocument();
    expect(screen.getByText("Being worked on · 0")).toBeInTheDocument();
    expect(within(screen.getByTestId("lane-cell-check")).getByText("Shop front colours")).toBeInTheDocument();
  });

  it("has its own pane on the phone", async () => {
    cards(seed());
    vi.stubGlobal("innerWidth", 400);
    vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }));
    render(<ProjectBoard projectId="p1" currentUserId="u1" />);
    expect(await screen.findByRole("tab", { name: "To check (1)" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Being worked on (0)" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText("Shop front colours")).toHaveLength(1));
    vi.unstubAllGlobals();
  });

  it("is in the move menu, reached by keyboard, and calls the route", async () => {
    cards(seed({ to_check_at: null }));
    const mark = vi.spyOn(checkApi, "mark").mockResolvedValue(undefined);
    render(<ProjectBoard projectId="p1" currentUserId="u1" />);
    const card = await screen.findByRole("button", { name: "Shop front colours" });
    fireEvent.keyDown(card, { key: "m" });
    fireEvent.click(screen.getByRole("menuitem", { name: "Move to To check" }));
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

  it("a comment typed for one card is not kept for the next", async () => {
    cards(seed(), seed({ id: "t2", title: "New price list" }));
    const { rerender } = render(<TaskModal projectId="p1" taskId="t1" currentUserId="u1" onClose={() => {}} />);
    fireEvent.change(await screen.findByLabelText("What needs changing"), { target: { value: "Wrong blue" } });
    rerender(<TaskModal projectId="p1" taskId="t2" currentUserId="u1" onClose={() => {}} />);
    expect(await screen.findByRole("heading", { name: "New price list", level: 1 })).toBeInTheDocument();
    expect(screen.getByLabelText("What needs changing")).toHaveValue("");
  });

  it("a card that was sent back but not read again offers only the reading", async () => {
    const list = cards(seed());
    const back = vi.spyOn(checkApi, "sendBack").mockResolvedValue(undefined);
    render(<TaskModal projectId="p1" taskId="t1" currentUserId="u1" onClose={() => {}} />);
    await screen.findByLabelText("What needs changing");
    list.mockRejectedValueOnce(new Error("offline"));
    fireEvent.click(screen.getByRole("button", { name: "Send back" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Saved, but the card could not be read again.");
    expect(screen.queryByRole("button", { name: "Send back" })).toBeNull();

    cards(seed({ to_check_at: null }));
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByRole("button", { name: "Mark to check" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(back).toHaveBeenCalledTimes(1);
  });

  it("a step the server refused can be tried again", async () => {
    cards(seed());
    vi.spyOn(checkApi, "sendBack").mockRejectedValue(new Error("no"));
    render(<TaskModal projectId="p1" taskId="t1" currentUserId="u1" onClose={() => {}} />);
    fireEvent.change(await screen.findByLabelText("What needs changing"), { target: { value: "Wrong blue" } });
    fireEvent.click(screen.getByRole("button", { name: "Send back" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That did not work. Try again.");
    expect(screen.getByLabelText("What needs changing")).toHaveValue("Wrong blue");
    expect(screen.getByRole("button", { name: "Send back" })).toBeEnabled();
  });

  it("a late answer for the card before does not replace the open one", async () => {
    const both = [seed(), seed({ id: "t2", title: "New price list" })];
    const list = cards(...both);
    vi.spyOn(checkApi, "sendBack").mockResolvedValue(undefined);
    const { rerender } = render(<TaskModal projectId="p1" taskId="t1" currentUserId="u1" onClose={() => {}} />);
    await screen.findByLabelText("What needs changing");
    let arrive = (_: any) => {};
    list.mockImplementationOnce(() => new Promise((resolve) => { arrive = resolve; }));
    fireEvent.click(screen.getByRole("button", { name: "Send back" }));
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));

    rerender(<TaskModal projectId="p1" taskId="t2" currentUserId="u1" onClose={() => {}} />);
    await screen.findByRole("heading", { name: "New price list", level: 1 });
    await act(async () => arrive(both));
    expect(screen.getByRole("heading", { name: "New price list", level: 1 })).toBeInTheDocument();
  });

  it("the comment sent back shows in the open card", async () => {
    cards(seed());
    vi.spyOn(checkApi, "sendBack").mockResolvedValue(undefined);
    render(<TaskModal projectId="p1" taskId="t1" currentUserId="u1" onClose={() => {}} />);
    fireEvent.change(await screen.findByLabelText("What needs changing"), { target: { value: "Wrong blue" } });
    vi.spyOn(projectsApi.tasks, "listComments").mockResolvedValue([
      { id: "c1", author_id: "u1", body: "Wrong blue" } as any,
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Send back" }));
    expect(await screen.findByText(/: Wrong blue/)).toBeInTheDocument();
  });

  it("the grid has room for every column of the board", async () => {
    cards(seed());
    render(<ProjectBoard projectId="p1" currentUserId="u1" />);
    fireEvent.click(await screen.findByRole("tab", { name: /Columns/ }));
    const css = readFileSync("src/apps/ProjectsApp/board/ProjectBoard.module.css", "utf8");
    // the number of columns varies: each gets its own track, and the row scrolls
    expect(css).toMatch(/\.cols \{[^}]*grid-auto-flow: column[^}]*grid-auto-columns: minmax\(\d+px, 1fr\)[^}]*overflow-x: auto/);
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
