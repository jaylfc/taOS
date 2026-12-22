import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Project } from "@/lib/projects";
import { ProjectRoutines } from "../ProjectRoutines";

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

function ok(data: unknown) {
  return { ok: true, status: 200, json: async () => data };
}

describe("ProjectRoutines", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn((url: string) => {
      if (url.includes("/routines") && !url.includes("/trigger")) {
        return Promise.resolve(ok({ items: [] }));
      }
      if (url.includes("/members")) {
        return Promise.resolve(ok({ items: [] }));
      }
      return Promise.resolve(ok({}));
    });
    vi.stubGlobal("fetch", fetchMock);
  });

  it("shows an empty state when the project has no routines", async () => {
    await act(async () => {
      render(<ProjectRoutines project={fakeProject} />);
    });
    expect(await screen.findByText(/no routines for this project yet/i)).toBeInTheDocument();
  });

  it("renders an existing cron routine with its schedule", async () => {
    fetchMock.mockImplementation((url: string) => {
      if (url.includes("/routines") && !url.includes("/trigger")) {
        return Promise.resolve(
          ok({
            items: [
              {
                id: "rtn-1",
                project_id: "p1",
                title: "Nightly sweep",
                body_template: "",
                assignee_id: null,
                trigger_kind: "cron",
                cron_expr: "0 3 * * *",
                webhook_token: null,
                enabled: 1,
                last_fired: null,
                next_fire: Date.now() / 1000 + 3600,
                created_by: "u1",
                created_at: 0,
                updated_at: 0,
              },
            ],
          }),
        );
      }
      return Promise.resolve(ok({ items: [] }));
    });

    await act(async () => {
      render(<ProjectRoutines project={fakeProject} />);
    });
    expect(await screen.findByText("Nightly sweep")).toBeInTheDocument();
    expect(screen.getByText(/every day at 3:00 am/i)).toBeInTheDocument();
    expect(screen.getAllByText(/UTC/).length).toBeGreaterThan(0);
  });

  it("submits the create form and refreshes the list", async () => {
    let created = false;
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (url.includes("/routines") && init?.method === "POST") {
        created = true;
        return Promise.resolve(ok({ id: "rtn-new", trigger_kind: "cron" }));
      }
      if (url.includes("/routines")) {
        return Promise.resolve(
          ok({ items: created ? [{ id: "rtn-new", title: "New routine", trigger_kind: "cron", cron_expr: "0 3 * * *", enabled: 1 }] : [] }),
        );
      }
      return Promise.resolve(ok({ items: [] }));
    });

    await act(async () => {
      render(<ProjectRoutines project={fakeProject} />);
    });

    fireEvent.change(screen.getByLabelText(/routine title/i), { target: { value: "New routine" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /create routine/i }));
    });

    await waitFor(() => expect(created).toBe(true));
    expect(await screen.findByText("New routine")).toBeInTheDocument();
  });

  it("applies a cron preset when clicked", async () => {
    await act(async () => {
      render(<ProjectRoutines project={fakeProject} />);
    });
    fireEvent.click(await screen.findByRole("button", { name: /daily at 3am/i }));
    expect(screen.getByLabelText(/cron expression/i)).toHaveValue("0 3 * * *");
  });

  it("calls the trigger endpoint when Run now is clicked", async () => {
    let triggered = false;
    fetchMock.mockImplementation((url: string) => {
      if (url.includes("/trigger")) {
        triggered = true;
        return Promise.resolve(ok({ ok: true, task: { id: "tsk-1" } }));
      }
      if (url.includes("/routines")) {
        return Promise.resolve(
          ok({
            items: [
              {
                id: "rtn-1",
                title: "Nightly sweep",
                trigger_kind: "api",
                cron_expr: null,
                webhook_token: null,
                enabled: 1,
                last_fired: null,
                next_fire: null,
                assignee_id: null,
              },
            ],
          }),
        );
      }
      return Promise.resolve(ok({ items: [] }));
    });

    await act(async () => {
      render(<ProjectRoutines project={fakeProject} />);
    });
    await screen.findByText("Nightly sweep");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /run now/i }));
    });
    await waitFor(() => expect(triggered).toBe(true));
  });
});

describe("ProjectRoutines edit/delete behavior", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url.includes("/members")) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            items: [
              { member_id: "agent-a", member_kind: "native", role: "member", project_id: "p1", added_at: 0 },
            ],
          }),
        });
      }
      if (url.endsWith("/routines") && (!init || init.method === undefined || init.method === "GET")) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            items: [
              {
                id: "rtn-1",
                project_id: "p1",
                title: "Nightly sweep",
                body_template: "Run checks",
                assignee_id: "agent-a",
                trigger_kind: "cron",
                cron_expr: "0 3 * * *",
                webhook_token: null,
                enabled: 1,
                last_fired: null,
                next_fire: Date.UTC(2026, 11, 23, 3, 0, 0) / 1000,
                created_by: "u1",
                created_at: 0,
                updated_at: 0,
              },
            ],
          }),
        });
      }
      if (url.includes("/routines/rtn-1") && init?.method === "PATCH") {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({}) });
      }
      if (url.includes("/routines/rtn-1") && init?.method === "DELETE") {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ ok: true }) });
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [] }) });
    });
    vi.stubGlobal("fetch", fetchMock);
  });

  it("edit_sends_only_changes", async () => {
    await act(async () => {
      render(<ProjectRoutines project={fakeProject} />);
    });

    fireEvent.click(await screen.findByRole("button", { name: /edit nightly sweep/i }));

    const titleInput = await screen.findByLabelText(/routine title/i);
    expect(titleInput).toHaveValue("Nightly sweep");

    // What starts a routine is locked, and the form says why.
    const trigger = screen.getByLabelText(/trigger kind/i);
    expect(trigger).toBeDisabled();
    expect(screen.getByText(/cannot be changed after creation/i)).toBeInTheDocument();

    fireEvent.change(titleInput, { target: { value: "Nightly sweep updated" } });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /save changes/i }));
    });

    const patchCall = fetchMock.mock.calls.find(
      (c: unknown[]) => typeof c[0] === "string" && c[0].includes("/routines/rtn-1") && (c[1] as RequestInit | undefined)?.method === "PATCH",
    );
    expect(patchCall).toBeTruthy();
    const body = JSON.parse(((patchCall![1] as RequestInit).body as string) || "{}");
    expect(body).toEqual({ title: "Nightly sweep updated" });
    expect(body).not.toHaveProperty("trigger_kind");
    expect(body).not.toHaveProperty("cron_expr");
    expect(body).not.toHaveProperty("body_template");
    expect(body).not.toHaveProperty("assignee_id");
  });

  it("weekly_preset_sends_its_pattern", async () => {
    await act(async () => {
      render(<ProjectRoutines project={fakeProject} />);
    });

    fireEvent.change(await screen.findByLabelText(/routine title/i), { target: { value: "Weekly check" } });
    fireEvent.click(screen.getByRole("button", { name: /every week/i }));

    const day = screen.getByLabelText(/day of week/i);
    const time = screen.getByLabelText(/time/i);
    fireEvent.change(day, { target: { value: "3" } });
    fireEvent.change(time, { target: { value: "14:30" } });

    // Schedule reads in words with UTC beside it.
    expect(screen.getAllByText(/wednesday/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/UTC/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Every week on Wednesday at 2:30 PM \(UTC\)/i)).toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /create routine/i }));
    });

    const postCall = fetchMock.mock.calls.find(
      (c: unknown[]) => typeof c[0] === "string" && c[0].endsWith("/routines") && (c[1] as RequestInit | undefined)?.method === "POST",
    );
    expect(postCall).toBeTruthy();
    const body = JSON.parse(((postCall![1] as RequestInit).body as string) || "{}");
    expect(body.cron_expr).toBe("30 14 * * 3");
    expect(body.trigger_kind).toBe("cron");
  });

  it("delete_only_after_confirm", async () => {
    await act(async () => {
      render(<ProjectRoutines project={fakeProject} />);
    });

    await screen.findByText("Nightly sweep");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /delete nightly sweep/i }));
    });

    // Confirmation shown, no delete yet.
    expect(screen.getByRole("dialog", { name: /delete routine/i })).toBeInTheDocument();
    const deleteCallsBefore = fetchMock.mock.calls.filter(
      (c: unknown[]) => typeof c[0] === "string" && c[0].includes("/routines/rtn-1") && (c[1] as RequestInit | undefined)?.method === "DELETE",
    );
    expect(deleteCallsBefore).toHaveLength(0);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    });

    const deleteCallsAfter = fetchMock.mock.calls.filter(
      (c: unknown[]) => typeof c[0] === "string" && c[0].includes("/routines/rtn-1") && (c[1] as RequestInit | undefined)?.method === "DELETE",
    );
    expect(deleteCallsAfter).toHaveLength(1);
  });
});
