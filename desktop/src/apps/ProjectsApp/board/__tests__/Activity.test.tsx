import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { Activity } from "../modal/Activity";
import { projectsApi } from "../../../../lib/projects";

const comment = (id: string, body: string) => ({ id, task_id: "t", author_id: "alex", body, created_at: 1 }) as never;
const settle = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });
const show = (taskId: string) => <Activity projectId="p" taskId={taskId} currentUserId="u1" />;

afterEach(() => vi.restoreAllMocks());

describe("the comments of a card", () => {
  it("leaves nothing of one card on the next one", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const list = vi.spyOn(projectsApi.tasks, "listComments").mockResolvedValueOnce([comment("c1", "Flour is late")]);
    const { rerender } = render(show("one"));
    await settle();
    expect(screen.getByText(/Flour is late/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Comment composer"), { target: { value: "for card one" } });
    list.mockRejectedValueOnce(new Error("500"));
    rerender(show("two"));
    await settle();
    expect(screen.queryByText(/Flour is late/)).toBeNull();
    expect(screen.getByLabelText("Comment composer")).toHaveValue("");
    expect(screen.getByRole("alert")).toHaveTextContent("The comments could not be loaded.");
  });

  it("keeps what is being typed when the same card is read again", async () => {
    vi.spyOn(projectsApi.tasks, "listComments").mockResolvedValue([]);
    const { rerender } = render(show("one"));
    await settle();
    fireEvent.change(screen.getByLabelText("Comment composer"), { target: { value: "half a sen" } });
    rerender(<Activity projectId="p" taskId="one" currentUserId="u1" rev={1} />);
    await settle();
    expect(screen.getByLabelText("Comment composer")).toHaveValue("half a sen");
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
