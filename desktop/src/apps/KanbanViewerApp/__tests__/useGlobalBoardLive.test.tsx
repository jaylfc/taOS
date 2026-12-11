import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { renderHook, act } from "@testing-library/react";

import {
  useGlobalBoardLive,
  resetGlobalBoardLiveState,
} from "../useGlobalBoardLive";

type MessageListener = (e: MessageEvent) => void;

interface MockEventSource {
  url: string;
  onopen: (() => void) | null;
  onmessage: MessageListener | null;
  onerror: ((e: Event) => void) | null;
  close: ReturnType<typeof vi.fn>;
  readyState: number;
  _fire: (data: unknown) => void;
  _fireError: () => void;
}

let lastEs: MockEventSource | null = null;
const allEs: MockEventSource[] = [];

const MockEventSourceCtor = vi.fn().mockImplementation(function (this: any, url: string) {
  this.url = url;
  this.onopen = null;
  this.onmessage = null;
  this.onerror = null;
  this.close = vi.fn();
  this.readyState = 0;
  this._fire = (data: unknown) => {
    (this as MockEventSource).onmessage?.({ data: JSON.stringify(data) } as MessageEvent);
  };
  this._fireError = () => {
    (this as MockEventSource).onerror?.(new Event("error"));
  };
  lastEs = this as MockEventSource;
  allEs.push(this as MockEventSource);
});

Object.assign(MockEventSourceCtor, { CONNECTING: 0, OPEN: 1, CLOSED: 2 });

function openStreams(): MockEventSource[] {
  return allEs.filter(
    (es) => es.close.mock.calls.length === 0 && es.readyState !== 2,
  );
}

beforeEach(() => {
  resetGlobalBoardLiveState();
  vi.stubGlobal("EventSource", MockEventSourceCtor);
  MockEventSourceCtor.mockClear();
  lastEs = null;
  allEs.length = 0;
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("useGlobalBoardLive", () => {
  it("subscribes to the global OS stream for projects.task.changed only", () => {
    renderHook(() => useGlobalBoardLive({ onTaskChanged: () => {} }));
    expect(MockEventSourceCtor).toHaveBeenCalledWith(
      "/api/os/events?kinds=projects.task.changed",
    );
  });

  it("uses ONE connection for the whole client (not per app / per project)", () => {
    renderHook(() => useGlobalBoardLive({ onTaskChanged: () => {} }));
    renderHook(() => useGlobalBoardLive({ projectFilter: "prj-a", onTaskChanged: () => {} }));
    // Two subscribers share the one multiplexed EventSource; at most one is open.
    expect(openStreams().length).toBeLessThanOrEqual(1);
  });

  // RED 1 (card): an event for project B arriving while the viewer is filtered
  // to project A must not silently mutate A's columns.
  it("drops a project B event while filtered to project A", () => {
    const onTaskChanged = vi.fn();
    renderHook(() =>
      useGlobalBoardLive({ projectFilter: "prj-a", onTaskChanged }),
    );

    act(() => {
      lastEs?.onopen?.();
    });

    act(() => {
      lastEs?._fire({
        kind: "projects.task.changed",
        id: "evt-b",
        ts: 1.0,
        project_id: "prj-b",
      });
    });

    expect(onTaskChanged).not.toHaveBeenCalled();
  });

  it("forwards a project A event while filtered to project A", () => {
    const onTaskChanged = vi.fn();
    renderHook(() =>
      useGlobalBoardLive({ projectFilter: "prj-a", onTaskChanged }),
    );

    act(() => {
      lastEs?.onopen?.();
    });
    act(() => {
      lastEs?._fire({
        kind: "projects.task.changed",
        id: "evt-a",
        ts: 1.0,
        project_id: "prj-a",
      });
    });

    expect(onTaskChanged).toHaveBeenCalledWith(
      expect.objectContaining({ project_id: "prj-a" }),
    );
  });

  it("forwards every project's event when no filter is set", () => {
    const onTaskChanged = vi.fn();
    renderHook(() => useGlobalBoardLive({ onTaskChanged }));

    act(() => {
      lastEs?.onopen?.();
    });
    act(() => {
      lastEs?._fire({ kind: "projects.task.changed", id: "e1", ts: 1.0, project_id: "prj-a" });
      lastEs?._fire({ kind: "projects.task.changed", id: "e2", ts: 2.0, project_id: "prj-b" });
    });

    expect(onTaskChanged).toHaveBeenCalledTimes(2);
  });

  it("drops an event with no project_id (cannot route it)", () => {
    const onTaskChanged = vi.fn();
    renderHook(() => useGlobalBoardLive({ onTaskChanged }));

    act(() => {
      lastEs?.onopen?.();
    });
    act(() => {
      lastEs?._fire({ kind: "projects.task.changed", id: "e3", ts: 1.0 });
    });

    expect(onTaskChanged).not.toHaveBeenCalled();
  });

  // RED 2 (card): the stale flag. Drop the stream and assert the UI reports
  // disconnected. This is the one a happy-path test cannot reach.
  it("reports stale when the stream drops", () => {
    vi.useFakeTimers();
    const { result } = renderHook(() =>
      useGlobalBoardLive({ onTaskChanged: () => {} }),
    );

    act(() => {
      lastEs?.onopen?.();
    });
    expect(result.current.connected).toBe(true);
    expect(result.current.stale).toBe(false);

    act(() => {
      if (lastEs) {
        lastEs.readyState = EventSource.CLOSED;
        lastEs._fireError();
      }
    });

    expect(result.current.connected).toBe(false);
    expect(result.current.stale).toBe(true);

    vi.useRealTimers();
  });
});