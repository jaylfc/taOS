import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, act } from "@testing-library/react";

import { KanbanViewerApp } from "../KanbanViewerApp";
import { resetGlobalBoardLiveState } from "../useGlobalBoardLive";

// The S2 stale-flag red test at the DOM level: drop the stream and assert the
// viewer reports disconnected, rather than quietly showing a frozen board.
// This is the one the card calls out: a happy-path test cannot reach it.

type MockResponse = { ok: boolean; status?: number; body: unknown };

const AGGREGATE_BODY = {
  items: [
    {
      project_id: "prj-a",
      name: "Alpha",
      slug: "alpha",
      tasks: [
        {
          id: "t1",
          project_id: "prj-a",
          title: "Task one",
          status: "open",
          priority: 2,
          labels: [],
          claimed_by: null,
          created_at: 1,
          updated_at: 1,
        },
      ],
    },
  ],
};

function mockFetch(responses: Record<string, MockResponse>) {
  return vi.fn().mockImplementation((input: string, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    const key = `${method} ${input}`;
    const hit = responses[key] ?? responses["*"];
    if (!hit) throw new Error(`Unmocked fetch: ${key}`);
    return Promise.resolve({
      ok: hit.ok,
      status: hit.status ?? (hit.ok ? 200 : 422),
      json: () => Promise.resolve(hit.body),
    });
  });
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

let lastEs: any = null;

const MockEventSourceCtor = vi.fn().mockImplementation(function (this: any) {
  this.url = "";
  this.onopen = null;
  this.onmessage = null;
  this.onerror = null;
  this.close = vi.fn();
  this.readyState = 0;
  this._fireError = () => {
    this.onerror?.(new Event("error"));
  };
  lastEs = this;
});
Object.assign(MockEventSourceCtor, { CONNECTING: 0, OPEN: 1, CLOSED: 2 });

beforeEach(() => {
  resetGlobalBoardLiveState();
  lastEs = null;
  vi.stubGlobal("EventSource", MockEventSourceCtor);
  MockEventSourceCtor.mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("KanbanViewerApp stale banner (red 2)", () => {
  it("shows the stale banner when the event stream drops", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({ "GET /api/projects/tasks/aggregate": { ok: true, body: AGGREGATE_BODY } }),
    );
    render(<KanbanViewerApp windowId="w1" />);

    // Initial aggregate load renders the board.
    await waitFor(() => expect(screen.getByText("Task one")).toBeTruthy());

    // Bring the stream up so the viewer is live (not stale) before we drop it.
    await act(async () => {
      lastEs?.onopen?.();
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(screen.queryByTestId("stale-banner")).toBeNull());

    // The stream drops: mark it closed and fire onerror, the way a real
    // EventSource behaves when the connection is lost.
    await act(async () => {
      if (lastEs) {
        lastEs.readyState = MockEventSourceCtor.CLOSED;
        lastEs._fireError();
      }
      await new Promise((r) => setTimeout(r, 0));
    });

    await waitFor(() => expect(screen.getByTestId("stale-banner")).toBeTruthy());
    expect(screen.getByText(/Live updates disconnected/)).toBeTruthy();
  });

  it("renders the board from the aggregate read with no stale banner once live", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({ "GET /api/projects/tasks/aggregate": { ok: true, body: AGGREGATE_BODY } }),
    );
    render(<KanbanViewerApp windowId="w1" />);

    await waitFor(() => expect(screen.getByText("Task one")).toBeTruthy());
    expect(screen.getByText("Alpha")).toBeTruthy();

    // Once the stream is up, the stale banner is gone.
    await act(async () => {
      lastEs?.onopen?.();
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(screen.queryByTestId("stale-banner")).toBeNull());
  });
});