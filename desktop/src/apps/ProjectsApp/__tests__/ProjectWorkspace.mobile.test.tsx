import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import type { Project } from "@/lib/projects";
import { ProjectWorkspace } from "../ProjectWorkspace";

vi.mock("../../../hooks/use-is-mobile", () => ({
  useIsMobile: vi.fn(),
}));
import { useIsMobile } from "../../../hooks/use-is-mobile";

// Mock heavy children: we only care about the tab strip switch here.
vi.mock("../board/ProjectBoard", () => ({ ProjectBoard: () => <div /> }));
vi.mock("../board/TaskModal", () => ({ TaskModal: () => <div /> }));
vi.mock("../canvas/CanvasView", () => ({ CanvasView: () => <div /> }));
vi.mock("../ProjectTaskList", () => ({ ProjectTaskList: () => <div /> }));
vi.mock("../ProjectMembers", () => ({ ProjectMembers: () => <div /> }));
vi.mock("../ProjectActivity", () => ({ ProjectActivity: () => <div /> }));
vi.mock("@/apps/FilesApp", () => ({ FilesApp: () => <div /> }));
vi.mock("@/apps/MessagesApp", () => ({ MessagesApp: () => <div /> }));
vi.mock("../overview/Overview", () => ({ Overview: () => <div data-testid="overview" /> }));

const fakeProject: Project = {
  id: "p1",
  slug: "p1",
  name: "P1",
  description: "",
  status: "active",
  created_by: "u1",
  created_at: 0,
  updated_at: 0,
};

describe("ProjectWorkspace tab strip", () => {
  let originalFetch: typeof fetch;

  beforeEach(() => {
    // ProjectWorkspace fires `fetch("/api/auth/me")` on mount. Stub it so the
    // test doesn't depend on jsdom's network or auth state.
    originalFetch = globalThis.fetch;
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ user: { id: "u1" } }),
    }) as unknown as typeof fetch;
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  it("renders WorkspaceTabPills on mobile", async () => {
    (useIsMobile as ReturnType<typeof vi.fn>).mockReturnValue(true);
    await act(async () => {
      render(<ProjectWorkspace project={fakeProject} onChanged={() => {}} />);
    });
    expect(screen.getByTestId("workspace-tab-pills-scroller")).toBeInTheDocument();
  });

  it("renders the desktop button strip on desktop", async () => {
    (useIsMobile as ReturnType<typeof vi.fn>).mockReturnValue(false);
    await act(async () => {
      render(<ProjectWorkspace project={fakeProject} onChanged={() => {}} />);
    });
    expect(screen.queryByTestId("workspace-tab-pills-scroller")).not.toBeInTheDocument();
  });

  it("defaults to the Workspace tab and renders the overview", async () => {
    (useIsMobile as ReturnType<typeof vi.fn>).mockReturnValue(false);
    await act(async () => {
      render(<ProjectWorkspace project={fakeProject} onChanged={() => {}} />);
    });
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId("overview")).toBeInTheDocument();
  });

  it("switches tabs when a tab is clicked", async () => {
    (useIsMobile as ReturnType<typeof vi.fn>).mockReturnValue(false);
    await act(async () => {
      render(<ProjectWorkspace project={fakeProject} onChanged={() => {}} />);
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "More" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("menuitem", { name: "Members" }));
    });
    expect(screen.getByRole("tab", { name: "Members" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByTestId("overview")).not.toBeInTheDocument();
  });

  it("renders the FAB on mobile when the Tasks tab is active", async () => {
    (useIsMobile as ReturnType<typeof vi.fn>).mockReturnValue(true);
    await act(async () => {
      render(<ProjectWorkspace project={fakeProject} onChanged={() => {}} />);
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Tasks" }));
    });
    expect(screen.getByLabelText("Create task")).toBeInTheDocument();
  });

  it("does not render the FAB on desktop", async () => {
    (useIsMobile as ReturnType<typeof vi.fn>).mockReturnValue(false);
    await act(async () => {
      render(<ProjectWorkspace project={fakeProject} onChanged={() => {}} />);
    });
    expect(screen.queryByLabelText("Create task")).not.toBeInTheDocument();
  });

  it("hides the FAB when a non-task tab is active on mobile", async () => {
    (useIsMobile as ReturnType<typeof vi.fn>).mockReturnValue(true);
    await act(async () => {
      render(<ProjectWorkspace project={fakeProject} onChanged={() => {}} />);
    });
    // Switch to Files tab via the mobile pill button.
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Files" }));
    });
    expect(screen.queryByLabelText("Create task")).not.toBeInTheDocument();
  });
});
