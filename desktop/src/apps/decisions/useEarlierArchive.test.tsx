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

function pageResp(ids: string[], nextCursor: string | null = null, baseTs = 1700001000) {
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
        decided_at: baseTs - i * 10,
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
    rerender({ q: "cat" });
    await waitFor(() => expect(result.current.rows?.map((r) => r.id)).toEqual(["cat-1"]));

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
    rerender({ q: "fresh" });
    expect(result.current.hasMore).toBe(false);

    await waitFor(() => expect(result.current.rows?.map((r) => r.id)).toEqual(["fresh-1"]));
    expect(result.current.cursor).toBe("cf2");

    await act(async () => {
      page2.resolve(pageResp(["stale-p2"]));
      await morePromise;
    });
    expect(result.current.rows?.map((r) => r.id)).toEqual(["fresh-1"]);
    expect(result.current.cursor).toBe("cf2");
  });

  it("re-queries Archive after clearing search on Pending tab and after switching tab within 180ms", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/decisions/earlier?limit=50&status=decided&q=x") return Promise.resolve(pageResp(["x-1"]));
        if (url === "/api/decisions/earlier?limit=50&status=decided&q=y") return Promise.resolve(pageResp(["y-1"]));
        return Promise.resolve(pageResp(["all-1"]));
      }),
    );

    const { result, rerender } = renderHook(
      ({ tab, q }) => useEarlierArchive(tab, q),
      { initialProps: { tab: "answered", q: "" } },
    );
    await act(async () => {
      await result.current.loadArchive();
    });
    expect(result.current.rows?.map((r) => r.id)).toEqual(["all-1"]);

    // Search "x" in Archive -> switch to Pending -> clear box -> return to Archive: must reload ""
    rerender({ tab: "answered", q: "x" });
    await waitFor(() => expect(result.current.rows?.map((r) => r.id)).toEqual(["x-1"]));
    rerender({ tab: "pending", q: "x" });
    rerender({ tab: "pending", q: "" });
    rerender({ tab: "answered", q: "" });
    await waitFor(() => expect(result.current.rows?.map((r) => r.id)).toEqual(["all-1"]));

    // Type "y" -> switch to Pending within 180ms (cancels timer) -> return to Archive: must run "y"
    rerender({ tab: "answered", q: "y" });
    rerender({ tab: "pending", q: "y" });
    rerender({ tab: "answered", q: "y" });
    await waitFor(() => expect(result.current.rows?.map((r) => r.id)).toEqual(["y-1"]));
  });

  it("allows silent refresh and loadMore to both complete regardless of arrival order", async () => {
    const p2A = deferred<Response>();
    const silentA = deferred<Response>();
    let page1Calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/decisions/earlier?limit=50&status=decided") {
          page1Calls += 1;
          if (page1Calls === 1) return Promise.resolve(pageResp(["p1"], "c2", 1700001000));
          return silentA.promise;
        }
        if (url === "/api/decisions/earlier?limit=50&status=decided&cursor=c2") return p2A.promise;
        return Promise.resolve(pageResp([]));
      }),
    );

    const { result } = renderHook(() => useEarlierArchive("answered", ""));
    await act(async () => {
      await result.current.loadArchive();
    });

    // Order A: silent refresh lands first, then loadMore lands -> BOTH rows present
    let moreP!: Promise<void>;
    let silentP!: Promise<boolean>;
    act(() => {
      moreP = result.current.loadMore();
      silentP = result.current.loadArchive({ silent: true });
    });
    await act(async () => {
      silentA.resolve(pageResp(["new-top", "p1"], "c2", 1700001010));
      await silentP;
    });
    expect(result.current.rows?.map((r) => r.id)).toEqual(["new-top", "p1"]);
    await act(async () => {
      p2A.resolve(pageResp(["p2"], null, 1700000900));
      await moreP;
    });
    expect(result.current.rows?.map((r) => r.id)).toEqual(["new-top", "p1", "p2"]);

    // Order B: loadMore lands first, then silent refresh lands -> BOTH rows present
    const p2B = deferred<Response>();
    const silentB = deferred<Response>();
    let bCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/decisions/earlier?limit=50&status=decided") {
          bCalls += 1;
          if (bCalls === 1) return Promise.resolve(pageResp(["b1"], "bc2", 1700001000));
          return silentB.promise;
        }
        if (url === "/api/decisions/earlier?limit=50&status=decided&cursor=bc2") return p2B.promise;
        return Promise.resolve(pageResp([]));
      }),
    );
    const { result: resB } = renderHook(() => useEarlierArchive("answered", ""));
    await act(async () => {
      await resB.current.loadArchive();
    });
    let moreB!: Promise<void>;
    let silB!: Promise<boolean>;
    act(() => {
      moreB = resB.current.loadMore();
      silB = resB.current.loadArchive({ silent: true });
    });
    await act(async () => {
      p2B.resolve(pageResp(["b2"], null, 1700000900));
      await moreB;
    });
    expect(resB.current.rows?.map((r) => r.id)).toEqual(["b1", "b2"]);
    await act(async () => {
      silentB.resolve(pageResp(["b-new", "b1"], "bc2", 1700001010));
      await silB;
    });
    expect(resB.current.rows?.map((r) => r.id)).toEqual(["b-new", "b1", "b2"]);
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

  it("replaces rows and cursor on silent refresh when rowsQuery differs from desiredQuery", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/decisions/earlier?limit=50&status=decided&q=x") {
          return Promise.resolve(pageResp(["x-1"], "cur-x", 1700000500));
        }
        return Promise.resolve(pageResp(["all-1"], "cur-all", 1700001000));
      }),
    );

    const { result, rerender } = renderHook(
      ({ tab, q }) => useEarlierArchive(tab, q),
      { initialProps: { tab: "answered", q: "x" } },
    );
    await waitFor(() => expect(result.current.rows?.map((r) => r.id)).toEqual(["x-1"]));
    expect(result.current.cursor).toBe("cur-x");

    // Switch to Pending, clear query, and receive a live event (silent refresh for "")
    rerender({ tab: "pending", q: "x" });
    rerender({ tab: "pending", q: "" });
    await act(async () => {
      await result.current.loadArchive({ silent: true });
    });

    // Must REPLACE (not merge into x-1) and update cursor to cur-all
    expect(result.current.rows?.map((r) => r.id)).toEqual(["all-1"]);
    expect(result.current.cursor).toBe("cur-all");
  });

  it("hides and blocks Load more while query differs, and restores it when returning within 180ms", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/decisions/earlier?limit=50&status=decided&q=a") {
        return Promise.resolve(pageResp(["a-1"], "cur-a"));
      }
      if (url === "/api/decisions/earlier?limit=50&status=decided&cursor=cur-a&q=a") {
        return Promise.resolve(pageResp(["a-2"], null));
      }
      return Promise.resolve(pageResp([]));
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result, rerender } = renderHook(
      ({ q }) => useEarlierArchive("answered", q),
      { initialProps: { q: "a" } },
    );
    await waitFor(() => expect(result.current.rows?.map((r) => r.id)).toEqual(["a-1"]));
    expect(result.current.hasMore).toBe(true);
    expect(result.current.cursor).toBe("cur-a");

    // Type "ab" (within 180ms): hasMore becomes false & loadMore is blocked, cursor preserved
    rerender({ q: "ab" });
    expect(result.current.hasMore).toBe(false);
    await act(async () => {
      await result.current.loadMore();
    });
    expect(fetchMock).not.toHaveBeenCalledWith(expect.stringContaining("cursor=cur-a"), expect.anything());

    // Return to "a" within 180ms: Load more is immediately back with cur-a
    rerender({ q: "a" });
    expect(result.current.hasMore).toBe(true);
    expect(result.current.cursor).toBe("cur-a");
  });
});
