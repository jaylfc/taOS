import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { History } from "../History";

// tsk-jn37rt: the History tab shows the card's mutation events (append-only),
// and a revert button appears ONLY for revertable events (field-bearing,
// non-comment). Comment events must never offer a revert.

const PRJ = "prj-1";
const TSK = "tsk-1";

function historyUrl(): string {
  return `/api/projects/${PRJ}/tasks/${TSK}/history`;
}

function makeEvent(over: Partial<{
  id: string; action: string; field: string | null; before: unknown; after: unknown;
}> = {}) {
  return {
    id: over.id ?? "evt-1",
    ts: 1796700000,
    action: over.action ?? "task.updated",
    actor_id: "usr-1",
    actor_kind: "human",
    field: over.field === undefined ? "status" : over.field,
    before: over.before === undefined ? "open" : over.before,
    after: over.after === undefined ? "closed" : over.after,
  };
}

function stubFetch(items: unknown[]) {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url === historyUrl()) {
      return { ok: true, json: async () => ({ items }) } as Response;
    }
    // revert POST
    return { ok: true, json: async () => makeEvent({ action: "task.reverted" }) } as Response;
  }));
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("History", () => {
  it("renders the mutation events with before and after values", async () => {
    stubFetch([makeEvent()]);
    render(<History projectId={PRJ} taskId={TSK} />);
    await waitFor(() => expect(screen.getByText("task.updated")).toBeInTheDocument());
    expect(screen.getByText(/open/)).toBeInTheDocument();
    expect(screen.getByText(/closed/)).toBeInTheDocument();
    expect(screen.getByText(/usr-1/)).toBeInTheDocument();
  });

  it("offers a revert button for a revertable event", async () => {
    stubFetch([makeEvent()]);
    render(<History projectId={PRJ} taskId={TSK} />);
    const btn = await screen.findByRole("button", { name: /revert/i });
    expect(btn).toBeInTheDocument();
  });

  it("does NOT offer a revert button for a comment event", async () => {
    stubFetch([makeEvent({
      id: "evt-c", action: "comment.added", field: null,
      before: null, after: { id: "cmt-1", body: "hi" },
    })]);
    render(<History projectId={PRJ} taskId={TSK} />);
    await waitFor(() => expect(screen.getByText("comment.added")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /revert/i })).not.toBeInTheDocument();
  });

  it("calls the revert endpoint and reloads after a revert", async () => {
    let calls = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        calls += 1;
        return { ok: true, json: async () => makeEvent({ action: "task.reverted" }) } as Response;
      }
      return { ok: true, json: async () => ({ items: [makeEvent()] }) } as Response;
    }));
    render(<History projectId={PRJ} taskId={TSK} />);
    const btn = await screen.findByRole("button", { name: /revert/i });
    fireEvent.click(btn);
    await waitFor(() => expect(calls).toBe(1));
    const called = (fetch as unknown as { mock: { calls: [string, RequestInit?][] } }).mock.calls
      .find(([, init]) => init?.method === "POST");
    expect(called?.[0]).toContain(`/api/projects/${PRJ}/tasks/${TSK}/revert`);
  });

  it("shows the error when history fails to load", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok: false, status: 500, text: async () => "boom",
    }) as Response));
    render(<History projectId={PRJ} taskId={TSK} />);
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
  });

  it("renders the values when EITHER side is non-null (task.created shows its title)", async () => {
    // tsk-jn37rt BLOCK round 3: task.created has before=null and after={title}.
    // The old AND-gate hid the whole pair, so a created card showed no title.
    stubFetch([makeEvent({
      id: "evt-new", action: "task.created", field: null,
      before: null, after: { title: "Fresh card" },
    })]);
    render(<History projectId={PRJ} taskId={TSK} />);
    await waitFor(() => expect(screen.getByText("task.created")).toBeInTheDocument());
    expect(screen.getByText(/Fresh card/)).toBeInTheDocument();
  });
});
