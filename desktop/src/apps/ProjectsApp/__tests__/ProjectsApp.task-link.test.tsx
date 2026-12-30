import type { ReactNode } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProjectsApp } from "../index";

const phone = vi.hoisted(() => ({ on: false }));
vi.mock("../../../hooks/use-is-mobile", () => ({ useIsMobile: () => phone.on }));
vi.mock("@/lib/projects", () => ({
  projectsApi: { list: async () => [{ id: "p1", name: "One" }, { id: "p2", name: "Two" }] },
}));
vi.mock("../ProjectList", () => ({
  ProjectList: ({ onSelect }: { onSelect: (id: string) => void }) => (
    <>
      <button onClick={() => onSelect("p1")}>One</button>
      <button onClick={() => onSelect("p2")}>Two</button>
    </>
  ),
}));
vi.mock("../ProjectWorkspace", () => ({
  ProjectWorkspace: (p: { project: { id: string }; taskId?: string }) => (
    <div data-testid="workspace">{p.project.id} {p.taskId ?? "no task"}</div>
  ),
}));
vi.mock("../../../components/mobile/MobileSplitView", () => ({
  MobileSplitView: (p: { list: ReactNode; detail: ReactNode; selectedId: string | null; onBack: () => void }) =>
    p.selectedId ? <><button onClick={p.onBack}>Back</button>{p.detail}</> : <>{p.list}</>,
}));

beforeEach(() => { phone.on = false; });

describe("Projects opened from a notification about a task", () => {
  it("opens the task once and not again after going back on a phone", async () => {
    phone.on = true;
    render(<ProjectsApp windowId="w" projectId="p1" tab="board" taskId="t1" />);
    expect(await screen.findByTestId("workspace")).toHaveTextContent("p1 t1");
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    fireEvent.click(screen.getByRole("button", { name: "One" }));
    expect(screen.getByTestId("workspace")).toHaveTextContent("p1 no task");
  });

  it("does not take the task into another project", async () => {
    render(<ProjectsApp windowId="w" projectId="p1" tab="board" taskId="t1" />);
    expect(await screen.findByTestId("workspace")).toHaveTextContent("p1 t1");
    fireEvent.click(screen.getByRole("button", { name: "Two" }));
    expect(screen.getByTestId("workspace")).toHaveTextContent("p2 no task");
  });

  it("does not show it when the project it belongs to is gone", async () => {
    render(<ProjectsApp windowId="w" projectId="gone" tab="board" taskId="t1" />);
    expect(await screen.findByTestId("workspace")).toHaveTextContent("p1 no task");
  });

  it("ignores the task of an earlier launch when a file or the members are opened", async () => {
    render(<ProjectsApp windowId="w" projectId="p1" tab="files" filePath="a.md" taskId="t1" />);
    expect(await screen.findByTestId("workspace")).toHaveTextContent("p1 no task");
  });
});
