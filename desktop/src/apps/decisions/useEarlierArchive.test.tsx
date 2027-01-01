import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { useEarlierArchive } from "./useEarlierArchive";

function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

function pageResp(ids: string[], nextCursor: string | null = null) {
  return {
    ok: true,
    json: async () => ({
      items: ids.map((id, i) => ({
        kind: "decision",
        id,
        who_asked: "bot",
        summary: id,
        outcome: "answered",
        granted: "ok",
        decided_at: 1700001000 - i * 10,
      })),
      next_cursor: nextCursor,
      has_more: nextCursor !== null,
      total_count: ids.length,
    }),
  } as Response;
}

describe("useEarlierArchive out-of-order and race guarantees", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("drops obsolete initial load and never starts legacy fallback when superseded by search", async () => {
    const first = deferred<Response>();
    let fallbackCalled = false;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/decisions/earlier?limit=50&status=decided") return first.promise;
        if (url === "/api/decisions/earlier?limit=50&status=decided&q=cat") return Promise.resolve(pageResp(["cat-1"]));
        if (url === "/api/decisions?status=answered") {
          fallbackCalled = true;
          return Promise.resolve({ ok: true, json: async () => [] } as Response);
        }
        return Promise.resolve(pageResp([]));
      }),
    );

    const { result, rerender } = renderHook(
      ({ q }) => useEarlierArchive("answered", q),
      { initialProps: { q: "" } },
    );

    let loadPromise!: Promise<boolean>;
    act(() => {
      loadPromise = result.current.loadArchive();
    });
    // User types "cat" before initial load resolves
    rerender({ q: "cat" });
    await waitFor(() => expect(result.current.rows?.map((r) => r.id)).toEqual(["cat-1"]));

    // Initial load now fails -> must be ignored and NEVER trigger legacy fallback
    await act(async () => {
      first.resolve({ ok: false, status: 500, json: async () => ({}) } as Response);
      await loadPromise;
    });
    expect(fallbackCalled).toBe(false);
    expect(result.current.rows?.map((r) => r.id)).toEqual(["cat-1"]);
  });

  it("drops stale loadMore response if rows/cursor were replaced by a new search", async () => {
    const page2 = deferred<Response>();
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/decisions/earlier?limit=50&status=decided") return Promise.resolve(pageResp(["p1"], "c2"));
        if (url === "/api/decisions/earlier?limit=50&status=decided&cursor=c2") return page2.promise;
        if (url === "/api/decisions/earlier?limit=50&status=decided&q=fresh") return Promise.resolve(pageResp(["fresh-1"], "cf2"));
        return Promise.resolve(pageResp([]));
      }),
    );

    const { result, rerender } = renderHook(
      ({ q }) => useEarlierArchive("answered", q),
      { initialProps: { q: "" } },
    );
    await act(async () => {
      await result.current.loadArchive();
    });
    expect(result.current.cursor).toBe("c2");

    let morePromise!: Promise<void>;
    act(() => {
      morePromise = result.current.loadMore();
    });
    // New search clears cursor at once and invalidates in-flight loadMore
    rerender({ q: "fresh" });
    expect(result.current.cursor).toBeNull();

    await waitFor(() => expect(result.current.rows?.map((r) => r.id)).toEqual(["fresh-1"]));
    expect(result.current.cursor).toBe("cf2");

    // Old page2 arrives late -> dropped
    await act(async () => {
      page2.resolve(pageResp(["stale-p2"]));
      await morePromise;
    });
    expect(result.current.rows?.map((r) => r.id)).toEqual(["fresh-1"]);
    expect(result.current.cursor).toBe("cf2");
  });

  it("rejects older response arriving after newer response for same query", async () => {
    const slow = deferred<Response>();
    let calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => {
        calls += 1;
        if (calls === 1) return slow.promise;
        return Promise.resolve(pageResp(["newer-row"]));
      }),
    );

    const { result } = renderHook(() => useEarlierArchive("answered", ""));
    let p1!: Promise<boolean>;
    act(() => {
      p1 = result.current.loadArchive();
    });
    await act(async () => {
      await result.current.loadArchive();
    });
    expect(result.current.rows?.map((r) => r.id)).toEqual(["newer-row"]);

    await act(async () => {
      slow.resolve(pageResp(["older-row"]));
      await p1;
    });
    expect(result.current.rows?.map((r) => r.id)).toEqual(["newer-row"]);
  });
});
