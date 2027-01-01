import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, Inbox, KeyRound, RefreshCw, ShieldQuestion } from "lucide-react";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOsEvents } from "@/hooks/use-os-events";
import { PersonRow, PillTabs, RoundButton, SideList, useCompact, useMenu } from "@/components/look";
import { serverErrorText } from "./decisions/serverError";
import {
  AuthRequestCard,
  ScopeRequestCard,
  type AuthRequest,
  type ScopeRequest,
} from "./decisions/requestCards";
import type { Decision, TabKey } from "./decisions/types";
import { TAB_LABEL } from "./decisions/types";
import { asDecisionList, relativeTime } from "./decisions/format";
import { DecisionRow } from "./decisions/DecisionRow";
import { DecisionDetail } from "./decisions/DecisionDetail";
import { EarlierDetail, plainScopeLabel, type EarlierItem } from "./decisions/EarlierDetail";
import { appendEarlierPage, earlierKey, fetchEarlierPage, mergeEarlierPage1 } from "./decisions/earlier";

const TABS: { id: TabKey; label: string }[] = [
  { id: "pending", label: "Pending" },
  { id: "answered", label: "Archive" },
  { id: "withdrawn", label: "Withdrawn" },
];

const NONE_FAILED: Record<TabKey, boolean> = { pending: false, answered: false, withdrawn: false };

type Selected =
  | { kind: "decision"; id: string }
  | { kind: "auth"; id: string }
  | { kind: "scope"; id: string }
  | { kind: "earlier"; id: string; itemKind: "scope_request" | "auth_request" };

function RequestRow({
  id,
  name,
  status,
  icon,
  dot = true,
  selected,
  onOpen,
}: {
  id: string;
  name: string;
  status: string;
  icon: typeof ShieldQuestion;
  dot?: boolean;
  selected: boolean;
  onOpen: () => void;
}) {
  const { bind, node } = useMenu(() => [{ label: "Open", action: onOpen }]);
  return (
    <>
      <PersonRow
        {...bind}
        id={id}
        name={name}
        status={status}
        icon={icon}
        dot={dot}
        selected={selected}
        onClick={onOpen}
      />
      {node}
    </>
  );
}

function formatArchiveRequestStatus(item: EarlierItem): string {
  const outcomeLabel =
    item.outcome === "allowed"
      ? "Allowed"
      : item.outcome === "refused"
        ? "Refused"
        : item.outcome
          ? item.outcome.charAt(0).toUpperCase() + item.outcome.slice(1)
          : "";
  const when = item.decided_at ? relativeTime(new Date(item.decided_at * 1000).toISOString()) : "";
  return [outcomeLabel, when].filter(Boolean).join(" \u00B7 ");
}

export function DecisionsApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [tab, setTab] = useState<TabKey>("pending");
  const [pending, setPending] = useState<Decision[]>([]);
  const [answeredFallback, setAnsweredFallback] = useState<Decision[]>([]);
  const [earlierArchive, setEarlierArchive] = useState<EarlierItem[] | null>(null);
  const [earlierCursor, setEarlierCursor] = useState<string | null>(null);
  const [earlierReachedEnd, setEarlierReachedEnd] = useState(false);
  const [earlierLoadingMore, setEarlierLoadingMore] = useState(false);
  const [earlierPartialError, setEarlierPartialError] = useState(false);
  const [earlierLoadMoreError, setEarlierLoadMoreError] = useState(false);
  const [archiveSearchError, setArchiveSearchError] = useState(false);
  const [withdrawn, setWithdrawn] = useState<Decision[]>([]);
  const [authRequests, setAuthRequests] = useState<AuthRequest[]>([]);
  const [scopeRequests, setScopeRequests] = useState<ScopeRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState<Record<TabKey, boolean>>(NONE_FAILED);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Selected | null>(null);
  // After an answer, or when the open entry went away, nothing is opened by
  // itself: a second click must never land on somebody else's request.
  const [rest, setRest] = useState<"saved" | "gone" | null>(null);
  const latestSeq = useRef(0);
  const reloadEpoch = useRef(0);
  const activeArchiveQuery = useRef("");
  const desiredArchiveQuery = useRef("");
  const earlierArchiveRef = useRef<EarlierItem[] | null>(null);
  earlierArchiveRef.current = earlierArchive;

  const load = useCallback(async (opts?: { silent?: boolean }) => {
    const seq = ++latestSeq.current;
    if (!opts?.silent) {
      reloadEpoch.current += 1;
      setLoading(true);
      setFailed(NONE_FAILED);
      setEarlierPartialError(false);
      setEarlierLoadMoreError(false);
    }
    void (async () => {
      try {
        const sRes = await fetch("/api/agents/scope-requests?status=pending", { credentials: "include" });
        if (sRes.ok) {
          const data = await sRes.json();
          const reqs = data?.requests;
          if (seq === latestSeq.current) setScopeRequests(Array.isArray(reqs) ? (reqs as ScopeRequest[]) : []);
        }
      } catch {
        // Best-effort: keep the last scope-request list in place.
      }
    })();
    try {
      const [pRes, rRes] = await Promise.all([
        fetch("/api/decisions?status=pending", { credentials: "include" }),
        fetch("/api/agents/auth-requests?status=pending", { credentials: "include" }),
      ]);
      if (pRes.ok) {
        const next = asDecisionList(await pRes.json());
        if (seq === latestSeq.current) setPending(next);
      }
      if (rRes.ok) {
        const data = await rRes.json();
        const reqs = (data?.requests ?? data ?? []) as AuthRequest[];
        if (seq === latestSeq.current) setAuthRequests(Array.isArray(reqs) ? reqs : []);
      }

      // Unified Archive from GET /api/decisions/earlier (one source, newest-first).
      // On silent refresh (live event / focus), merge page 1 into already-loaded pages
      // without touching earlierCursor once pages are loaded (unless a >50-new gap forces replace).
      let earlierOk = false;
      let answeredOk = false;
      try {
        const searchQ = activeArchiveQuery.current;
        const page = await fetchEarlierPage({ q: searchQ || undefined });
        if (page && seq === latestSeq.current && searchQ === activeArchiveQuery.current) {
          earlierOk = true;
          answeredOk = true;
          setEarlierPartialError(false);
          const prev = earlierArchiveRef.current;
          if (opts?.silent && prev !== null) {
            const merged = mergeEarlierPage1(prev, page.items, { hasMore: page.hasMore });
            setEarlierArchive(merged.items);
            if (merged.replaced) {
              setEarlierCursor(page.nextCursor);
              setEarlierReachedEnd(!page.hasMore);
            }
          } else {
            setEarlierArchive(page.items);
            setEarlierCursor(page.nextCursor);
            setEarlierReachedEnd(!page.hasMore);
          }
        }
      } catch {
        earlierOk = false;
      }
      if (!earlierOk) {
        if (seq === latestSeq.current) setEarlierPartialError(true);
        try {
          const aRes = await fetch("/api/decisions?status=answered", { credentials: "include" });
          answeredOk = aRes.ok;
          if (aRes.ok) {
            const next = asDecisionList(await aRes.json());
            if (seq === latestSeq.current) {
              setEarlierArchive(null);
              setAnsweredFallback(next);
            }
          }
        } catch {
          answeredOk = false;
        }
      }

      let withdrawnOk = false;
      try {
        const wRes = await fetch("/api/decisions?status=withdrawn", { credentials: "include" });
        withdrawnOk = wRes.ok;
        if (wRes.ok) {
          const next = asDecisionList(await wRes.json());
          if (seq === latestSeq.current) setWithdrawn(next);
        }
      } catch {
        withdrawnOk = false;
      }
      if (seq === latestSeq.current) setFailed({ pending: !pRes.ok, answered: !answeredOk, withdrawn: !withdrawnOk });
    } catch {
      if (seq === latestSeq.current) setFailed({ pending: true, answered: true, withdrawn: true });
    } finally {
      if (!opts?.silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const refreshSilently = useCallback(() => load({ silent: true }), [load]);
  useRefreshOnFocus(refreshSilently);
  const { stale } = useOsEvents(["decision.answered", "decision.note", "decision.withdrawn", "request.decided"], () => {
    void refreshSilently();
  });

  const loadMoreEarlier = useCallback(async () => {
    if (!earlierCursor || earlierReachedEnd || earlierLoadingMore) return;
    const epoch = reloadEpoch.current;
    const searchQ = activeArchiveQuery.current;
    setEarlierLoadingMore(true);
    setEarlierLoadMoreError(false);
    try {
      const page = await fetchEarlierPage({ cursor: earlierCursor, q: searchQ || undefined });
      if (epoch !== reloadEpoch.current || searchQ !== activeArchiveQuery.current) return;
      if (page) {
        setEarlierArchive((prev) => appendEarlierPage(prev ?? [], page.items));
        setEarlierCursor(page.nextCursor);
        setEarlierReachedEnd(!page.hasMore);
      } else {
        setEarlierLoadMoreError(true);
      }
    } catch {
      if (epoch === reloadEpoch.current) setEarlierLoadMoreError(true);
    } finally {
      setEarlierLoadingMore(false);
    }
  }, [earlierCursor, earlierReachedEnd, earlierLoadingMore]);

  const runArchiveSearch = useCallback(async (searchWord: string) => {
    activeArchiveQuery.current = searchWord;
    reloadEpoch.current += 1;
    setEarlierLoadMoreError(false);
    setArchiveSearchError(false);
    try {
      const page = await fetchEarlierPage({ q: searchWord || undefined });
      if (searchWord !== desiredArchiveQuery.current) return;
      if (page) {
        setEarlierPartialError(false);
        setArchiveSearchError(false);
        setEarlierArchive(page.items);
        setEarlierCursor(page.nextCursor);
        setEarlierReachedEnd(!page.hasMore);
      } else {
        setArchiveSearchError(true);
      }
    } catch {
      if (searchWord === desiredArchiveQuery.current) {
        setArchiveSearchError(true);
      }
    }
  }, []);

  // Server-backed search for the Archive tab: debounced q query matched by word
  // (not a counter), so typing "a" -> "ab" -> "a" within 180ms still accepts "a".
  useEffect(() => {
    const trimmed = query.trim();
    desiredArchiveQuery.current = trimmed;
    if (trimmed === activeArchiveQuery.current) return;
    if (tab !== "answered" && trimmed === "") return;
    const timer = setTimeout(() => {
      void runArchiveSearch(trimmed);
    }, 180);
    return () => clearTimeout(timer);
  }, [query, tab, runArchiveSearch]);

  const answer = useCallback(
    async (id: string, value: string | string[], otherValue?: string, note?: string, deviceRights?: string[]) => {
      const body: Record<string, unknown> = { value };
      if (deviceRights?.length) body.device_rights = deviceRights;
      if (otherValue !== undefined) body.other_value = otherValue;
      if (note !== undefined) body.note = note;
      const res = await fetch(`/api/decisions/${id}/answer`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(serverErrorText(data, "Could not record answer."));
      }
      setSelected(null);
      setRest("saved");
      await load({ silent: true });
    },
    [load],
  );

  const addNote = useCallback(
    async (id: string, text: string) => {
      const res = await fetch(`/api/decisions/${id}/note`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(serverErrorText(data, "Could not add note."));
      }
      await load({ silent: true });
    },
    [load],
  );

  const requestResolved = useCallback(() => {
    setRest("saved");
    void load({ silent: true });
  }, [load]);

  const list = tab === "pending" ? pending : tab === "answered" ? answeredFallback : withdrawn;
  const q = query.trim().toLowerCase();
  const filtered = useMemo(() => {
    if (tab === "answered" && earlierArchive !== null) return [];
    if (!q) return list;
    return list.filter((d) => {
      const name = d.from_name ?? "";
      const withdrawnBy = `${d.withdrawn_by ?? ""} ${d.withdrawn_by_name ?? ""}`;
      const hay = `${d.question} ${d.from_agent} ${name} ${withdrawnBy} ${d.project_id ?? ""} ${d.context ?? ""}`.toLowerCase();
      return hay.includes(q);
    });
  }, [list, q, tab, earlierArchive]);

  const filteredArchive = useMemo(() => {
    if (tab !== "answered" || earlierArchive === null) return [];
    // When Archive search is active, results already come from the server's q filter.
    return earlierArchive;
  }, [earlierArchive, tab]);

  const filteredAuth = useMemo(() => {
    if (tab !== "pending") return [];
    if (!q) return authRequests;
    return authRequests.filter((r) => `${r.identity_claim} ${r.framework} ${r.reason ?? ""}`.toLowerCase().includes(q));
  }, [authRequests, q, tab]);

  const filteredScope = useMemo(() => {
    if (tab !== "pending") return [];
    if (!q) return scopeRequests;
    return scopeRequests.filter((r) =>
      `${r.agent_display_name ?? ""} ${r.canonical_id} ${r.reason ?? ""} ${r.project_id ?? ""}`.toLowerCase().includes(q),
    );
  }, [scopeRequests, q, tab]);

  useEffect(() => {
    if (!selected) return;
    if (tab === "answered" && earlierArchive !== null) {
      const ok = filteredArchive.some((it) =>
        selected.kind === "earlier"
          ? it.kind === selected.itemKind && it.id === selected.id
          : selected.kind === "decision" && (it.kind === "decision" || it.kind === "pairing") && it.id === selected.id,
      );
      if (ok) return;
      setSelected(null);
      setRest((was) => was ?? "gone");
      return;
    }
    const shown = selected.kind === "decision" ? filtered : selected.kind === "auth" ? filteredAuth : filteredScope;
    if (shown.some((entry) => entry.id === selected.id)) return;
    setSelected(null);
    setRest((was) => was ?? "gone");
  }, [filtered, filteredArchive, filteredAuth, filteredScope, selected, tab, earlierArchive]);

  useEffect(() => {
    if (compact || selected || rest) return;
    if (tab === "pending") {
      if (filteredAuth[0]) { setSelected({ kind: "auth", id: filteredAuth[0].id }); return; }
      if (filteredScope[0]) { setSelected({ kind: "scope", id: filteredScope[0].id }); return; }
      if (filtered[0]) { setSelected({ kind: "decision", id: filtered[0].id }); return; }
      return;
    }
    if (tab === "answered" && earlierArchive !== null) {
      const first = filteredArchive[0];
      if (!first) return;
      if (first.kind === "scope_request" || first.kind === "auth_request") {
        setSelected({ kind: "earlier", id: first.id, itemKind: first.kind });
      } else {
        setSelected({ kind: "decision", id: first.id });
      }
      return;
    }
    if (filtered[0]) setSelected({ kind: "decision", id: filtered[0].id });
  }, [compact, selected, tab, filtered, filteredArchive, filteredAuth, filteredScope, rest, earlierArchive]);

  const selectedDecision = useMemo(() => {
    if (selected?.kind !== "decision") return null;
    if (tab === "answered" && earlierArchive !== null) {
      const found = earlierArchive.find(
        (it) => (it.kind === "decision" || it.kind === "pairing") && it.id === selected.id,
      );
      return found ? (found as unknown as Decision) : null;
    }
    return list.find((d) => d.id === selected.id) ?? null;
  }, [selected, tab, earlierArchive, list]);

  const selectedAuth = selected?.kind === "auth" ? authRequests.find((r) => r.id === selected.id) ?? null : null;
  const selectedScope = selected?.kind === "scope" ? scopeRequests.find((r) => r.id === selected.id) ?? null : null;
  const selectedEarlier =
    selected?.kind === "earlier" && earlierArchive !== null
      ? earlierArchive.find((r) => r.id === selected.id && r.kind === selected.itemKind) ?? null
      : null;
  const paneOpen = Boolean(selectedDecision || selectedAuth || selectedScope || selectedEarlier);

  const pendingCount = pending.length + authRequests.length + scopeRequests.length;
  const tabItems = TABS.map((t) => ({
    ...t,
    label: t.id === "pending" && pendingCount > 0 ? `Pending (${pendingCount})` : t.label,
  }));

  const isEmpty =
    filtered.length === 0 &&
    filteredArchive.length === 0 &&
    filteredAuth.length === 0 &&
    filteredScope.length === 0;

  const side = (
    <SideList
      title="Decisions"
      query={query}
      onQueryChange={setQuery}
      searchLabel="Search decisions"
      searchPlaceholder="Search"
    >
      <div className="px-1">
        <PillTabs
          id="decisions"
          label="Decision lists"
          tabs={tabItems}
          active={tab}
          onSelect={(id) => {
            setTab(id as TabKey);
            setSelected(null);
            setRest(null);
          }}
          className="w-full [&_[role=tab]]:min-w-0 [&_[role=tab]]:flex-1 [&_[role=tab]]:shrink [&_[role=tab]]:px-1 [&_[role=tab]]:text-[11px] sm:[&_[role=tab]]:text-[12px] [&_[role=tablist]]:w-full [&_[role=tablist]]:gap-0"
        />
      </div>
      {stale && <p className="m-0 px-2.5 pt-2 text-[11px] text-shell-text/70" aria-label="live updates paused">Live updates paused</p>}
      {tab === "answered" && earlierPartialError && !failed.answered && (
        <div role="alert" className="mx-2 mt-2 flex items-center justify-between gap-2 rounded-lg bg-shell-surface-active px-2.5 py-1.5 text-xs text-shell-danger">
          <span>Access-request history unavailable.</span>
          <button type="button" onClick={() => void load()} className="underline">Retry</button>
        </div>
      )}
      {tab === "answered" && archiveSearchError && (
        <div role="alert" className="mx-2 mt-2 flex items-center justify-between gap-2 rounded-lg bg-shell-surface-active px-2.5 py-1.5 text-xs text-shell-danger">
          <span>Could not search. Try again.</span>
          <button type="button" onClick={() => void runArchiveSearch(query.trim())} className="underline">Retry</button>
        </div>
      )}
      {loading ? (
        <p className="m-0 px-2.5 py-4 text-sm text-shell-text/70">Loading...</p>
      ) : failed[tab] && isEmpty ? (
        <div role="alert" className="flex flex-col items-start gap-2 px-2.5 py-4">
          <p className="m-0 text-sm text-shell-danger">Could not load decisions. Check your connection and try again.</p>
          <button type="button" onClick={() => void load()} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-shell-surface-active px-4 text-sm font-medium text-shell-text">
            <RefreshCw size={14} aria-hidden="true" />
            Try again
          </button>
        </div>
      ) : isEmpty ? (
        <div className="flex flex-col items-center gap-2 px-2.5 py-10 text-center">
          <Inbox size={24} className="text-shell-text/50" aria-hidden="true" />
          <p className="m-0 text-sm text-shell-text/70">
            {q
              ? "No decision matches."
              : tab === "pending"
                ? "No decisions waiting on you."
                : tab === "answered"
                  ? "No answered decisions yet."
                  : "No withdrawn decisions."}
          </p>
        </div>
      ) : (
        <div className="flex flex-col gap-0.5" role="list" aria-label={`${TAB_LABEL[tab]} decisions`}>
          {tab === "pending" &&
            filteredAuth.map((req) => (
              <div role="listitem" key={`auth:${req.id}`}>
                <RequestRow
                  id={req.id}
                  name={req.identity_claim}
                  status={`${req.framework} \u00B7 Asks for access \u00B7 ${req.created_ts ? relativeTime(req.created_ts) : "just now"}`}
                  icon={ShieldQuestion}
                  selected={selected?.kind === "auth" && selected.id === req.id}
                  onOpen={() => { setRest(null); setSelected({ kind: "auth", id: req.id }); }}
                />
              </div>
            ))}
          {tab === "pending" &&
            filteredScope.map((req) => (
              <div role="listitem" key={`scope:${req.id}`}>
                <RequestRow
                  id={req.id}
                  name={req.agent_display_name?.trim() || req.canonical_id}
                  status={`${req.canonical_id} \u00B7 Asks for more rights \u00B7 ${req.created_ts ? relativeTime(req.created_ts) : "just now"}`}
                  icon={KeyRound}
                  selected={selected?.kind === "scope" && selected.id === req.id}
                  onOpen={() => { setRest(null); setSelected({ kind: "scope", id: req.id }); }}
                />
              </div>
            ))}
          {tab === "answered" && earlierArchive !== null
            ? filteredArchive.map((item) =>
                item.kind === "scope_request" || item.kind === "auth_request" ? (
                  <div role="listitem" key={earlierKey(item)}>
                    <RequestRow
                      id={item.id}
                      name={item.who_asked || item.id}
                      status={formatArchiveRequestStatus(item)}
                      icon={item.kind === "scope_request" ? KeyRound : ShieldQuestion}
                      dot={false}
                      selected={selected?.kind === "earlier" && selected.id === item.id && selected.itemKind === item.kind}
                      onOpen={() => {
                        setRest(null);
                        setSelected({ kind: "earlier", id: item.id, itemKind: item.kind as "scope_request" | "auth_request" });
                      }}
                    />
                  </div>
                ) : (
                  <div role="listitem" key={earlierKey(item)}>
                    <DecisionRow
                      decision={item as unknown as Decision}
                      selected={selected?.kind === "decision" && selected.id === item.id}
                      onOpen={() => { setRest(null); setSelected({ kind: "decision", id: item.id }); }}
                      menu={() => [{ label: "Open", action: () => { setRest(null); setSelected({ kind: "decision", id: item.id }); } }]}
                    />
                  </div>
                ),
              )
            : filtered.map((d) => (
                <div role="listitem" key={d.id}>
                  <DecisionRow
                    decision={d}
                    selected={selected?.kind === "decision" && selected.id === d.id}
                    onOpen={() => { setRest(null); setSelected({ kind: "decision", id: d.id }); }}
                    menu={() => [{ label: "Open", action: () => { setRest(null); setSelected({ kind: "decision", id: d.id }); } }]}
                  />
                </div>
              ))}
          {tab === "answered" && earlierArchive !== null && earlierCursor && !earlierReachedEnd && (
            <div className="flex w-full flex-col gap-1 px-1 py-2">
              {earlierLoadMoreError && (
                <p role="alert" className="m-0 text-center text-xs text-shell-danger">Could not load older items. Try again.</p>
              )}
              <button
                type="button"
                onClick={() => void loadMoreEarlier()}
                disabled={earlierLoadingMore}
                className="inline-flex min-h-11 w-full items-center justify-center rounded-full bg-shell-surface-active px-4 text-sm font-medium text-shell-text"
              >
                {earlierLoadingMore ? "Loading..." : "Load more"}
              </button>
            </div>
          )}
        </div>
      )}
      {!loading && isEmpty && tab === "answered" && earlierArchive !== null && earlierCursor && !earlierReachedEnd && (
        <div className="flex w-full flex-col gap-1 px-1 pb-4">
          {earlierLoadMoreError && (
            <p role="alert" className="m-0 text-center text-xs text-shell-danger">Could not load older items. Try again.</p>
          )}
          <button
            type="button"
            onClick={() => void loadMoreEarlier()}
            disabled={earlierLoadingMore}
            className="inline-flex min-h-11 w-full items-center justify-center rounded-full bg-shell-surface-active px-4 text-sm font-medium text-shell-text"
          >
            {earlierLoadingMore ? "Loading..." : "Load more"}
          </button>
        </div>
      )}
    </SideList>
  );

  const detail = (
    <div className="min-h-0 min-w-0 flex-1 overflow-y-auto px-5 py-5 max-md:px-4">
      {selectedAuth ? (
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
          <section className="flex flex-col gap-2" aria-label="Access request">
            <ul className="m-0 flex list-none flex-col gap-2 p-0">
              <AuthRequestCard key={selectedAuth.id} req={selectedAuth} onResolved={requestResolved} />
            </ul>
          </section>
        </div>
      ) : selectedScope ? (
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
          <section className="flex flex-col gap-2" aria-label="Scope request">
            <ul className="m-0 flex list-none flex-col gap-2 p-0">
              <ScopeRequestCard key={selectedScope.id} req={selectedScope} onResolved={requestResolved} />
            </ul>
          </section>
        </div>
      ) : selectedEarlier ? (
        <EarlierDetail item={selectedEarlier} />
      ) : selectedDecision ? (
        <DecisionDetail key={selectedDecision.id} decision={selectedDecision} onAnswer={answer} onAddNote={addNote} />
      ) : (
        <div className="flex h-full flex-col items-center justify-center gap-2 py-16 text-center">
          <Inbox size={28} className="text-shell-text/40" aria-hidden="true" />
          <p className="m-0 text-sm text-shell-text/70">
            {rest === "saved"
              ? "Answer saved."
              : tab === "pending"
                ? "Pick a request or decision to answer it."
                : "Pick a decision to see its details."}
          </p>
        </div>
      )}
    </div>
  );

  const selectedTitle = selectedAuth
    ? selectedAuth.identity_claim
    : selectedScope
      ? selectedScope.agent_display_name?.trim() || selectedScope.canonical_id
      : selectedEarlier
        ? selectedEarlier.who_asked
        : selectedDecision?.question ?? "";

  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {(!compact || !paneOpen) && side}
      {compact ? (
        paneOpen && (
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="flex shrink-0 items-center gap-2 px-3 pt-3">
              <RoundButton icon={ChevronLeft} label="Back to decisions" onClick={() => setSelected(null)} />
              <span className="min-w-0 flex-1 truncate text-sm font-semibold">{selectedTitle}</span>
            </div>
            {detail}
          </div>
        )
      ) : (
        <main className="flex min-h-0 min-w-0 flex-1 flex-col">{detail}</main>
      )}
    </div>
  );
}
