import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, renderHook, act, waitFor } from "@testing-library/react";
import { TaskCard } from "../TaskCard";
import { TaskModal } from "../TaskModal";
import { useBoardData } from "../useBoardData";
import { MobileBoardCarousel } from "../../mobile/MobileBoardCarousel";
import { MobileTaskModal } from "../../mobile/MobileTaskModal";
import { projectsApi } from "../../../../lib/projects";

const LINE = "Writing the order form";
const MARKUP = '<img src=x onerror="alert(1)"> **not bold**';

const seed = (over: Record<string, unknown> = {}) => ({
  id: "t1", project_id: "p1", parent_task_id: null, title: "Order a cake", body: "",
  status: "claimed", priority: 1, labels: [], assignee_id: null, claimed_by: "bot",
  claimed_at: null, closed_at: null, closed_by: null, close_reason: null, element_id: null,
  created_by: "u", created_at: "2026-12-28T00:00:00Z", updated_at: "2026-12-28T00:00:00Z",
  status_note: LINE, status_note_at: 1,
  ...over,
}) as any;

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(projectsApi.elements, "list").mockResolvedValue([]);
  vi.spyOn(projectsApi.tasks, "list").mockResolvedValue([]);
  vi.spyOn(projectsApi.tasks, "listRelationships").mockResolvedValue([]);
  vi.spyOn(projectsApi.tasks, "listComments").mockResolvedValue([]);
  vi.spyOn(projectsApi.tasks, "getContext").mockResolvedValue({
    project: { id: "p1", name: null, description: null },
    ancestry: [], blockers: [], is_blocked: false,
  });
});

describe("status line", () => {
  it("shows under the title on a card", () => {
    render(<TaskCard task={seed()} onOpen={() => {}} />);
    expect(screen.getByText("Order a cake").nextElementSibling).toHaveTextContent(LINE);
  });

  it("is read out with the card", () => {
    render(<TaskCard task={seed()} onOpen={() => {}} />);
    expect(screen.getByRole("button", { name: "Order a cake" })).toHaveAccessibleDescription(LINE);
  });

  it("is absent when there is none", () => {
    render(<TaskCard task={seed({ status_note: "" })} onOpen={() => {}} />);
    expect(screen.queryByTestId("status-line")).toBeNull();
  });

  it("shows markup as text", () => {
    const { container } = render(<TaskCard task={seed({ status_note: MARKUP })} onOpen={() => {}} />);
    expect(screen.getByTestId("status-line").textContent).toBe(MARKUP);
    expect(container.querySelector("img[src='x']")).toBeNull();
  });

  it("shows on a phone board card", () => {
    render(
      <MobileBoardCarousel
        columns={[{ id: "claimed", label: "Claimed" }]}
        tasksByColumn={{ claimed: [seed()] }}
        groupBy={null}
        onOpenTask={() => {}}
      />,
    );
    expect(screen.getByTestId("status-line")).toHaveTextContent(LINE);
  });

  it("shows in the card details", async () => {
    vi.spyOn(projectsApi.tasks, "list").mockResolvedValue([seed()]);
    render(<TaskModal projectId="p1" taskId="t1" currentUserId="u1" onClose={() => {}} />);
    await waitFor(() => expect(screen.getByTestId("status-line")).toHaveTextContent(LINE));
  });

  it.each([["desktop", 1280], ["phone", 390]])("follows live changes in open %s details", async (_name, width) => {
    const before = window.innerWidth;
    window.innerWidth = width;
    const media = vi.spyOn(window, "matchMedia").mockImplementation((query) => ({
      matches: width < 768, media: query, addEventListener: () => {}, removeEventListener: () => {},
    }) as unknown as MediaQueryList);
    try {
      const list = vi.spyOn(projectsApi.tasks, "list").mockResolvedValue([seed()]);
      const details = (rev: number) => (
        <TaskModal projectId="p1" taskId="t1" currentUserId="u1" liveRev={rev} onClose={() => {}} />
      );
      const { rerender } = render(details(0));
      await waitFor(() => expect(screen.getByTestId("status-line")).toHaveTextContent(LINE));
      list.mockResolvedValue([seed({ status_note: "Baking it" })]);
      rerender(details(1));
      await waitFor(() => expect(screen.getByTestId("status-line")).toHaveTextContent("Baking it"));
      list.mockResolvedValue([seed({ status: "open", claimed_by: null, status_note: "", status_note_at: null })]);
      rerender(details(2));
      await waitFor(() => expect(screen.queryByTestId("status-line")).toBeNull());
    } finally {
      window.innerWidth = before;
      media.mockRestore();
    }
  });

  it("shows in the phone card details", () => {
    render(
      <MobileTaskModal
        task={seed()} onClose={() => {}} onPrev={() => {}} onNext={() => {}}
        onChangeStatus={() => {}} hasPrev={false} hasNext={false}
      />,
    );
    expect(screen.getByTestId("status-line")).toHaveTextContent(LINE);
  });

  it.each([
    ["task.released", {}],
    ["task.claimed", { claimed_by: "other" }],
    ["task.closed", {}],
    ["task.parked", {}],
    ["task.quarantined", {}],
    ["task.unquarantined", {}],
    ["task.updated", { patch: { status: "open" } }],
  ])("is dropped from the board on %s", async (kind, extra) => {
    vi.spyOn(projectsApi.tasks, "list").mockImplementation(async (_p, status) =>
      status === "claimed" ? [seed()] : [],
    );
    const { result } = renderHook(() => useBoardData("p1"));
    await waitFor(() => expect(result.current.tasks.length).toBe(1));
    act(() => result.current.applyEvent({ kind, payload: { id: "t1", ...extra }, ts: 0 }));
    expect(result.current.tasks[0].status_note).toBe("");
  });

  it("arrives with a task.updated event and survives a title edit", async () => {
    vi.spyOn(projectsApi.tasks, "list").mockImplementation(async (_p, status) =>
      status === "claimed" ? [seed({ status_note: "" })] : [],
    );
    const { result } = renderHook(() => useBoardData("p1"));
    await waitFor(() => expect(result.current.tasks.length).toBe(1));
    act(() => result.current.applyEvent({ kind: "task.updated", payload: { id: "t1", patch: { status_note: LINE } }, ts: 0 }));
    act(() => result.current.applyEvent({ kind: "task.updated", payload: { id: "t1", patch: { title: "New" } }, ts: 0 }));
    expect(result.current.tasks[0].status_note).toBe(LINE);
  });
});
