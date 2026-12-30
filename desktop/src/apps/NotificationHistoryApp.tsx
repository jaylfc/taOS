import { useState, useEffect, useMemo, useRef, useCallback, useId } from "react";
import { History, SlidersHorizontal } from "lucide-react";
import { PillButton, RoundButton, SearchField, useCompact } from "@/components/look";
import type { Notification } from "@/stores/notification-store";
import { useNotificationStore } from "@/stores/notification-store";
import {
  fetchNotificationHistory,
  fetchNotificationHistorySources,
  type NotificationHistoryQuery,
} from "@/lib/server-notifications";
import {
  SEARCH_DEBOUNCE_MS,
  PAGE_SIZE,
  rangeBounds,
  type RangeKey,
  type StateKey,
} from "./notifications/history-utils";
import { HistoryRow } from "./notifications/HistoryRow";
import { HistoryFilters } from "./notifications/HistoryFilters";

export { SEARCH_DEBOUNCE_MS, rangeBounds };

export function NotificationHistoryApp({ windowId: _windowId }: { windowId: string }) {
  const idPrefix = useId();
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const [q, setQ] = useState("");
  const [sources, setSources] = useState<string[]>([]);
  const [levels, setLevels] = useState<string[]>([]);
  const [range, setRange] = useState<RangeKey>("all");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [stateFilter, setStateFilter] = useState<StateKey>("all");
  const [availableSources, setAvailableSources] = useState<string[]>([]);
  const notifications = useNotificationStore((s) => s.notifications);

  const [items, setItems] = useState<Notification[]>([]);
  const [nextBefore, setNextBefore] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setQ(searchInput), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    const controller = new AbortController();
    fetchNotificationHistorySources(controller.signal)
      .then((s) => setAvailableSources(s))
      .catch(() => {});
    return () => controller.abort();
  }, []);

  const query = useMemo<NotificationHistoryQuery>(() => {
    const { since, until } = rangeBounds(range, customFrom, customTo);
    return { q, sources, levels, since, until, state: stateFilter, limit: PAGE_SIZE };
  }, [q, sources, levels, range, customFrom, customTo, stateFilter]);

  const localArchived = useMemo(() => {
    const { since, until } = rangeBounds(range, customFrom, customTo);
    const search = q.trim().toLowerCase();
    return notifications
      .filter(n => n.archived && !n.id.startsWith("srv-"))
      .filter(n => {
        if (search) {
          const title = n.title.toLowerCase();
          const body = n.body.toLowerCase();
          if (!title.includes(search) && !body.includes(search)) return false;
        }
        if (sources.length > 0 && !sources.includes(n.source)) return false;
        if (levels.length > 0 && !levels.includes(n.level)) return false;
        const tsSec = n.timestamp / 1000;
        if (since !== undefined && tsSec < since) return false;
        if (until !== undefined && tsSec > until) return false;
        switch (stateFilter) {
          case "all": return true;
          case "unread": return !n.read;
          case "archived": return true;
        }
      })
      .sort((a, b) => b.timestamp - a.timestamp);
  }, [notifications, q, sources, levels, range, customFrom, customTo, stateFilter]);

  useEffect(() => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setLoadingMore(false);
    setError(null);
    fetchNotificationHistory(query, controller.signal)
      .then((page) => {
        if (controller.signal.aborted) return;
        setItems(page.items);
        setNextBefore(page.nextBefore);
      })
      .catch((err) => {
        if (controller.signal.aborted || (err as Error).name === "AbortError") return;
        setItems([]);
        setNextBefore(null);
        setError(err instanceof Error ? err.message : "Failed to load history");
      })
      .finally(() => {
        if (abortRef.current === controller) setLoading(false);
      });
    return () => controller.abort();
  }, [query, reloadKey]);

  const loadMore = useCallback(() => {
    if (!nextBefore || loadingMore) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoadingMore(true);
    fetchNotificationHistory({ ...query, before: nextBefore }, controller.signal)
      .then((page) => {
        if (controller.signal.aborted) return;
        setItems((prev) => {
          const seen = new Set(prev.map((n) => n.id));
          return [...prev, ...page.items.filter((n) => !seen.has(n.id))];
        });
        setNextBefore(page.nextBefore);
      })
      .catch((err) => {
        if (controller.signal.aborted || (err as Error).name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Failed to load more");
      })
      .finally(() => {
        if (abortRef.current === controller) setLoadingMore(false);
      });
  }, [nextBefore, loadingMore, query]);

  const toggleExpanded = useCallback((id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const filtersActive =
    q.trim() !== "" || sources.length > 0 || levels.length > 0 || range !== "all" || stateFilter !== "all";

  const clearFilters = () => {
    setSearchInput("");
    setQ("");
    setSources([]);
    setLevels([]);
    setRange("all");
    setCustomFrom("");
    setCustomTo("");
    setStateFilter("all");
  };

  const statusText = loading
    ? "Loading history"
    : error
      ? "Failed to load history"
      : `${items.length + localArchived.length}${nextBefore ? "+" : ""} notification${items.length + localArchived.length !== 1 ? "s" : ""}`;

  const rows = (list: Notification[], label: string) => (
    <ul aria-label={label} className="divide-y divide-shell-border overflow-hidden rounded-[20px] bg-shell-surface">
      {list.map((n) => (
        <HistoryRow key={n.id} n={n} expanded={expanded.has(n.id)} onToggle={toggleExpanded} />
      ))}
    </ul>
  );

  return (
    <div ref={root} className="flex h-full min-h-0 flex-col bg-shell-bg text-shell-text">
      <div className="flex shrink-0 items-center gap-3 border-b border-shell-border px-4 py-3">
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-base font-semibold">Notification History</h1>
          <p className="text-xs text-shell-text/70" aria-live="polite">{statusText}</p>
        </div>
        {filtersActive && <PillButton onClick={clearFilters} accessibleName="Clear all filters">Clear filters</PillButton>}
        {compact && (
          <RoundButton
            icon={SlidersHorizontal}
            label={filtersOpen ? "Hide filters" : "Show filters"}
            aria-expanded={filtersOpen}
            onClick={() => setFiltersOpen((v) => !v)}
          />
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
          <SearchField value={searchInput} onChange={setSearchInput} label="Search notification history" placeholder="Search notifications" />
          {(!compact || filtersOpen) && (
            <HistoryFilters
              idPrefix={idPrefix}
              availableSources={availableSources}
              sources={sources}
              setSources={setSources}
              levels={levels}
              setLevels={setLevels}
              range={range}
              setRange={setRange}
              customFrom={customFrom}
              setCustomFrom={setCustomFrom}
              customTo={customTo}
              setCustomTo={setCustomTo}
              stateFilter={stateFilter}
              setStateFilter={setStateFilter}
            />
          )}
          {localArchived.length > 0 && (
            <section className="flex flex-col gap-1.5">
              <h2 className="px-1 text-xs font-medium text-shell-text/70">On this device</h2>
              {rows(localArchived, "Notifications on this device")}
            </section>
          )}
          {loading ? (
            <p className="px-4 py-12 text-center text-[13px] text-shell-text/70">Loading history...</p>
          ) : (
            <>
              {items.length > 0 && rows(items, "Notification history results")}
              {items.length === 0 && localArchived.length === 0 && !error && (
                <div className="px-4 py-12 text-center">
                  <History aria-hidden="true" size={24} className="mx-auto mb-2 text-shell-text/70" />
                  <p className="text-[13px] text-shell-text/70">{filtersActive ? "No matching notifications" : "No notifications yet"}</p>
                </div>
              )}
              {error && (
                <div role="alert" className="flex flex-col items-center gap-3 px-4 py-4">
                  <p className="text-[13px] text-shell-danger">{error}</p>
                  <PillButton onClick={() => { if (items.length === 0) setReloadKey((k) => k + 1); else { setError(null); loadMore(); } }}>Retry</PillButton>
                </div>
              )}
              {nextBefore && !error && (
                <PillButton className="self-center" onClick={loadMore} disabled={loadingMore}>{loadingMore ? "Loading..." : "Load more"}</PillButton>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
