import { useCallback, useEffect, useRef, useState } from "react";
import { asDecisionList } from "./format";
import type { Decision } from "./types";
import type { EarlierItem } from "./EarlierDetail";
import { appendEarlierPage, fetchEarlierPage, mergeEarlierPage1 } from "./earlier";

export type ArchiveError = "load" | "partial" | "search" | "loadMore" | null;

export interface EarlierArchiveState {
  rows: EarlierItem[] | null;
  fallbackRows: Decision[];
  cursor: string | null;
  hasMore: boolean;
  query: string;
  error: ArchiveError;
  loadingMore: boolean;
}

/**
 * Single owner of the Decisions Archive state and pagination.
 *
 * Ordering rule:
 * - Every request (load, silent refresh, search, load more, fallback) gets the
 *   next monotonic `reqId`.
 * - An answer may write ONLY if its `reqQuery` still equals `desiredQuery` AND
 *   `reqId > lastWrittenReqId` (nothing issued later has already written).
 * - An obsolete answer returns at once and never starts the legacy fallback.
 * - `loadMore` additionally requires that neither rows nor cursor were replaced
 *   while it was in flight (`replaceGen` unchanged).
 */
export function useEarlierArchive(tab: string, rawQuery: string) {
  const [state, setState] = useState<EarlierArchiveState>({
    rows: null,
    fallbackRows: [],
    cursor: null,
    hasMore: false,
    query: "",
    error: null,
    loadingMore: false,
  });

  const nextReqId = useRef(0);
  const lastWrittenReqId = useRef(0);
  const replaceGen = useRef(0);
  const desiredQuery = useRef("");
  const rowsRef = useRef<EarlierItem[] | null>(null);
  const cursorRef = useRef<string | null>(null);
  const hasMoreRef = useRef(false);
  const loadingMoreRef = useRef(false);

  rowsRef.current = state.rows;
  cursorRef.current = state.cursor;
  hasMoreRef.current = state.hasMore;
  loadingMoreRef.current = state.loadingMore;

  const canWrite = (reqId: number, reqQuery: string) =>
    reqQuery === desiredQuery.current && reqId > lastWrittenReqId.current;

  const loadArchive = useCallback(async (opts?: { silent?: boolean; searchWord?: string; isSearch?: boolean }) => {
    const reqQuery = opts?.searchWord !== undefined ? opts.searchWord : desiredQuery.current;
    const reqId = ++nextReqId.current;
    if (!opts?.silent) {
      replaceGen.current += 1;
      setState((s) => ({
        ...s,
        query: reqQuery,
        cursor: null,
        hasMore: false,
        error: null,
      }));
    }

    let page: Awaited<ReturnType<typeof fetchEarlierPage>> = null;
    try {
      page = await fetchEarlierPage({ q: reqQuery || undefined });
    } catch {
      page = null;
    }

    if (!canWrite(reqId, reqQuery)) return true;

    if (page) {
      lastWrittenReqId.current = reqId;
      const prev = rowsRef.current;
      if (opts?.silent && prev !== null) {
        const merged = mergeEarlierPage1(prev, page.items, { hasMore: page.hasMore });
        if (merged.replaced) {
          replaceGen.current += 1;
          setState((s) => ({
            ...s,
            rows: merged.items,
            cursor: page.nextCursor,
            hasMore: page.hasMore,
            query: reqQuery,
            error: null,
          }));
        } else {
          setState((s) => ({
            ...s,
            rows: merged.items,
            query: reqQuery,
            error: null,
          }));
        }
      } else {
        replaceGen.current += 1;
        setState((s) => ({
          ...s,
          rows: page.items,
          cursor: page.nextCursor,
          hasMore: page.hasMore,
          query: reqQuery,
          error: null,
        }));
      }
      return true;
    }

    if (opts?.isSearch) {
      lastWrittenReqId.current = reqId;
      setState((s) => ({ ...s, error: "search" }));
      return false;
    }

    // Legacy fallback ONLY if this request is still current.
    try {
      const aRes = await fetch("/api/decisions?status=answered", { credentials: "include" });
      if (!canWrite(reqId, reqQuery)) return true;
      lastWrittenReqId.current = reqId;
      if (aRes.ok) {
        const next = asDecisionList(await aRes.json());
        if (!canWrite(reqId - 1, reqQuery) && reqQuery !== desiredQuery.current) return true;
        replaceGen.current += 1;
        setState((s) => ({
          ...s,
          rows: null,
          fallbackRows: next,
          cursor: null,
          hasMore: false,
          query: reqQuery,
          error: "partial",
        }));
        return true;
      }
    } catch {
      if (!canWrite(reqId, reqQuery)) return true;
    }

    lastWrittenReqId.current = reqId;
    setState((s) => ({ ...s, error: "load" }));
    return false;
  }, []);

  const loadMore = useCallback(async () => {
    const cur = cursorRef.current;
    if (!cur || !hasMoreRef.current || loadingMoreRef.current) return;
    const reqQuery = desiredQuery.current;
    const reqId = ++nextReqId.current;
    const baseGen = replaceGen.current;
    setState((s) => ({ ...s, loadingMore: true, error: s.error === "loadMore" ? null : s.error }));
    let page: Awaited<ReturnType<typeof fetchEarlierPage>> = null;
    try {
      page = await fetchEarlierPage({ cursor: cur, q: reqQuery || undefined });
    } catch {
      page = null;
    } finally {
      setState((s) => ({ ...s, loadingMore: false }));
    }
    if (replaceGen.current !== baseGen || !canWrite(reqId, reqQuery)) return;
    lastWrittenReqId.current = reqId;
    if (page) {
      setState((s) => ({
        ...s,
        rows: appendEarlierPage(s.rows ?? [], page.items),
        cursor: page.nextCursor,
        hasMore: page.hasMore,
        error: null,
      }));
    } else {
      setState((s) => ({ ...s, error: "loadMore" }));
    }
  }, []);

  const retrySearch = useCallback(() => {
    const word = desiredQuery.current;
    void loadArchive({ searchWord: word, isSearch: true });
  }, [loadArchive]);

  useEffect(() => {
    const trimmed = rawQuery.trim();
    const prevDesired = desiredQuery.current;
    desiredQuery.current = trimmed;
    if (trimmed === prevDesired) return;
    if (tab !== "answered" && trimmed === "") return;
    // Clear cursor at once on a new search so "Load more" waits for its first page.
    replaceGen.current += 1;
    setState((s) => ({ ...s, cursor: null, hasMore: false, error: s.error === "search" ? null : s.error }));
    const timer = setTimeout(() => {
      void loadArchive({ searchWord: trimmed, isSearch: true });
    }, 180);
    return () => clearTimeout(timer);
  }, [rawQuery, tab, loadArchive]);

  return {
    ...state,
    loadArchive,
    loadMore,
    retrySearch,
  };
}
