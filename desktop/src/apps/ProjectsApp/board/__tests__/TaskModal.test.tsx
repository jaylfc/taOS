import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { TaskModal } from "../TaskModal";
import { projectsApi } from "../../../../lib/projects";
import type { ProjectTask } from "../../../../lib/projects";

const sampleTask: ProjectTask = {
  id: "t1", project_id: "p1", parent_task_id: null,
  title: "Spec the kanban", body: "Body text",
  status: "open", priority: 0, labels: [], assignee_id: null,
  claimed_by: null, claimed_at: null, closed_at: null, closed_by: null, close_reason: null,
  element_id: null,
  created_by: "u", created_at: 0, updated_at: 0,
};

beforeEach(() => {
  vi.spyOn(projectsApi.tasks, "list").mockResolvedValue([]);
  vi.spyOn(projectsApi.tasks, "listRelationships").mockResolvedValue([]);
  vi.spyOn(projectsApi.tasks, "listComments").mockResolvedValue([]);
  vi.spyOn(projectsApi.tasks, "getContext").mockResolvedValue({
    project: { id: "p1", name: null, description: null },
    ancestry: [],
    blockers: [],
    is_blocked: false,
  });
});

describe("TaskModal", () => {
  it("renders nothing when taskId is null", () => {
    const { container } = render(<TaskModal projectId="p1" taskId={null} currentUserId="u1" onClose={() => {}} />);
    expect(container.firstChild).toBeNull();
  });

  it("renders title + close button when taskId is set", async () => {
    vi.spyOn(projectsApi.tasks, "list").mockResolvedValue([sampleTask]);
    render(<TaskModal projectId="p1" taskId="t1" currentUserId="u1" onClose={() => {}} />);
    await waitFor(() => expect(screen.getByText("Spec the kanban")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /Close/i })).toBeInTheDocument();
  });

  it("calls onClose when Escape is pressed", async () => {
    const onClose = vi.fn();
    vi.spyOn(projectsApi.tasks, "list").mockResolvedValue([sampleTask]);
    render(<TaskModal projectId="p1" taskId="t1" currentUserId="u1" onClose={onClose} />);
    await waitFor(() => expect(screen.getByText("Spec the kanban")).toBeInTheDocument());
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(onClose).toHaveBeenCalled();
  });

  it("keeps typed labels when another writer changes the card, and saves what was typed", async () => {
    const list = vi.spyOn(projectsApi.tasks, "list").mockResolvedValue([{ ...sampleTask, labels: ["old"] }]);
    const update = vi.spyOn(projectsApi.tasks, "update").mockResolvedValue({ ...sampleTask, labels: ["mine"] });
    const props = { projectId: "p1", taskId: "t1", currentUserId: "u1", onClose: () => {} };
    const { rerender } = render(<TaskModal {...props} liveRev={0} />);
    fireEvent.click(await screen.findByText("old"));
    fireEvent.change(screen.getByLabelText("Labels"), { target: { value: "mine" } });

    list.mockResolvedValue([{ ...sampleTask, labels: ["theirs"], title: "Renamed by another" }]);
    rerender(<TaskModal {...props} liveRev={1} />);
    await screen.findByText("Renamed by another"); // everything else follows
    await act(async () => {}); // let the field take over the new value, if it would
    expect(screen.getByLabelText("Labels")).toHaveValue("mine");
    fireEvent.keyDown(screen.getByLabelText("Labels"), { key: "Enter" });
    await waitFor(() => expect(update).toHaveBeenCalledWith("p1", "t1", { labels: ["mine"] }));
  });

  it("labels typed on one card never land in the next card", async () => {
    vi.spyOn(projectsApi.tasks, "list").mockResolvedValue([
      { ...sampleTask, labels: ["old"] },
      { ...sampleTask, id: "t2", title: "Second card", labels: ["other"] },
    ]);
    const update = vi.spyOn(projectsApi.tasks, "update").mockResolvedValue(sampleTask);
    const props = { projectId: "p1", currentUserId: "u1", onClose: () => {} };
    const { rerender } = render(<TaskModal {...props} taskId="t1" />);
    fireEvent.click(await screen.findByText("old"));
    fireEvent.change(screen.getByLabelText("Labels"), { target: { value: "mine" } });
    rerender(<TaskModal {...props} taskId="t2" />);
    await screen.findByText("Second card");
    expect(await screen.findByText("other")).toBeInTheDocument();
    expect(screen.queryByDisplayValue("mine")).toBeNull();
    expect(update).not.toHaveBeenCalledWith("p1", "t2", expect.anything());
  });

  it("an opened field nobody typed in follows the change, so leaving it never puts the old value back", async () => {
    const list = vi.spyOn(projectsApi.tasks, "list").mockResolvedValue([{ ...sampleTask, labels: ["old"] }]);
    const props = { projectId: "p1", taskId: "t1", currentUserId: "u1", onClose: () => {} };
    const { rerender } = render(<TaskModal {...props} liveRev={0} />);
    fireEvent.click(await screen.findByText("old"));
    list.mockResolvedValue([{ ...sampleTask, labels: ["theirs"] }]);
    rerender(<TaskModal {...props} liveRev={1} />);
    await waitFor(() => expect(screen.getByLabelText("Labels")).toHaveValue("theirs"));
  });

  it("after Escape the field shows the newest value, not the draft", async () => {
    const list = vi.spyOn(projectsApi.tasks, "list").mockResolvedValue([{ ...sampleTask, labels: ["old"] }]);
    const props = { projectId: "p1", taskId: "t1", currentUserId: "u1", onClose: () => {} };
    const { rerender } = render(<TaskModal {...props} liveRev={0} />);
    fireEvent.click(await screen.findByText("old"));
    fireEvent.change(screen.getByLabelText("Labels"), { target: { value: "mine" } });
    list.mockResolvedValue([{ ...sampleTask, labels: ["theirs"], title: "Renamed by another" }]);
    rerender(<TaskModal {...props} liveRev={1} />);
    await screen.findByText("Renamed by another");
    await act(async () => {}); // let the field take over the new value, if it would
    fireEvent.keyDown(screen.getByLabelText("Labels"), { key: "Escape" });
    fireEvent.click(await screen.findByText("theirs"));
    expect(screen.getByLabelText("Labels")).toHaveValue("theirs");
  });
});
