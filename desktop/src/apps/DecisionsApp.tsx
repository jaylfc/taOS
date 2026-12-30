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

const TABS: { id: TabKey; label: string }[] = [
  { id: "pending", label: "Pending" },
  { id: "answered", label: "Archive" },
  { id: "withdrawn", label: "Withdrawn" },
];

type Selected =
  | { kind: "decision"; id: string }
  | { kind: "auth"; id: string }
  | { kind: "scope"; id: string };

function RequestRow({
  id,
  name,
  status,
  icon,
  selected,
  onOpen,
}: {
  id: string;
  name: string;
  status: string;
  icon: typeof ShieldQuestion;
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
        dot
        selected={selected}
        onClick={onOpen}
      />
      {node}
    </>
  );
}

export function DecisionsApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [tab, setTab] = useState<TabKey>("pending");
  const [pending, setPending] = useState<Decision[]>([]);
  const [answered, setAnswered] = useState<Decision[]>([]);
  const [withdrawn, setWithdrawn] = useState<Decision[]>([]);
  const [authRequests, setAuthRequests] = useState<AuthRequest[]>([]);
  const [scopeRequests, setScopeRequests] = useState<ScopeRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Selected | null>(null);
  const [answerSaved, setAnswerSaved] = useState(false);
  const latestSeq = useRef(0);

  const load = useCallback(async (opts?: { silent?: boolean }) => {
    const seq = ++latestSeq.current;
    if (!opts?.silent) {
      setLoading(true);
      setLoadError(null);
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
      const [pRes, aRes, rRes] = await Promise.all([
        fetch("/api/decisions?status=pending", { credentials: "include" }),
        fetch("/api/decisions?status=answered", { credentials: "include" }),
        fetch("/api/agents/auth-requests?status=pending", { credentials: "include" }),
      ]);
      let gotAny = false;
      if (pRes.ok) {
        const next = asDecisionList(await pRes.json());
        if (seq === latestSeq.current) {
          setPending(next);
          gotAny = true;
        }
      }
      if (aRes.ok) {
        const next = asDecisionList(await aRes.json());
        if (seq === latestSeq.current) {
          setAnswered(next);
          gotAny = true;
        }
      }
      if (rRes.ok) {
        const data = await rRes.json();
        const reqs = (data?.requests ?? data ?? []) as AuthRequest[];
        if (seq === latestSeq.current) {
          setAuthRequests(Array.isArray(reqs) ? reqs : []);
          gotAny = true;
        }
      }
      try {
        const wRes = await fetch("/api/decisions?status=withdrawn", { credentials: "include" });
        if (wRes.ok) {
          const next = asDecisionList(await wRes.json());
          if (seq === latestSeq.current) {
            setWithdrawn(next);
            gotAny = true;
          }
        }
      } catch {
        // Best-effort: keep the last withdrawn list in place.
      }
      if (!gotAny && seq === latestSeq.current) {
        setLoadError("Could not load decisions. Check your connection and try again.");
      } else if (seq === latestSeq.current) {
        setLoadError(null);
      }
    } catch {
      if (seq === latestSeq.current) setLoadError("Could not load decisions. Check your connection and try again.");
    } finally {
      if (!opts?.silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const refreshSilently = useCallback(() => load({ silent: true }), [load]);
  useRefreshOnFocus(refreshSilently);
  const { stale } = useOsEvents(["decision.answered", "decision.note", "decision.withdrawn"], () => {
    void refreshSilently();
  });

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
      if (compact) {
        setSelected(null);
      } else {
        setSelected(null);
        setAnswerSaved(true);
      }
      await load({ silent: true });
    },
    [load, compact],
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

  const list = tab === "pending" ? pending : tab === "answered" ? answered : withdrawn;
  const q = query.trim().toLowerCase();
  const filtered = useMemo(() => {
    if (!q) return list;
    return list.filter((d) => {
      const name = d.from_agent_name ?? "";
      const withdrawnBy = d.withdrawn_by_name ?? d.withdrawn_by ?? "";
      const hay = `${d.question} ${d.from_agent} ${name} ${withdrawnBy} ${d.project_id ?? ""} ${d.context ?? ""}`.toLowerCase();
      return hay.includes(q);
    });
  }, [list, q]);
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
    if (selected.kind === "decision" && !filtered.some((d) => d.id === selected.id)) setSelected(null);
    if (selected.kind === "auth" && !filteredAuth.some((r) => r.id === selected.id)) setSelected(null);
    if (selected.kind === "scope" && !filteredScope.some((r) => r.id === selected.id)) setSelected(null);
  }, [filtered, filteredAuth, filteredScope, selected]);

  useEffect(() => {
    if (compact || selected) return;
    if (answerSaved) return;
    if (tab === "pending") {
      if (filteredAuth[0]) { setSelected({ kind: "auth", id: filteredAuth[0].id }); return; }
      if (filteredScope[0]) { setSelected({ kind: "scope", id: filteredScope[0].id }); return; }
      if (filtered[0]) { setSelected({ kind: "decision", id: filtered[0].id }); return; }
      return;
    }
    if (filtered[0]) setSelected({ kind: "decision", id: filtered[0].id });
  }, [compact, selected, tab, filtered, filteredAuth, filteredScope, answerSaved]);

  const selectedDecision = selected?.kind === "decision" ? list.find((d) => d.id === selected.id) ?? null : null;
  const selectedAuth = selected?.kind === "auth" ? authRequests.find((r) => r.id === selected.id) ?? null : null;
  const selectedScope = selected?.kind === "scope" ? scopeRequests.find((r) => r.id === selected.id) ?? null : null;
  const paneOpen = Boolean(selectedDecision || selectedAuth || selectedScope);

  const pendingCount = pending.length + authRequests.length + scopeRequests.length;
  const tabItems = TABS.map((t) => ({
    ...t,
    label: t.id === "pending" && pendingCount > 0 ? `Pending (${pendingCount})` : t.label,
  }));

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
            setAnswerSaved(false);
          }}
          className="w-full [&_[role=tab]]:px-1.5 [&_[role=tab]]:text-[12px] [&_[role=tablist]]:justify-between [&_[role=tablist]]:gap-0"
        />
      </div>
      {stale && <p className="m-0 px-2.5 pt-2 text-[11px] text-shell-text/70" aria-label="live updates paused">Live updates paused</p>}
      {loading ? (
        <p className="m-0 px-2.5 py-4 text-sm text-shell-text/70">Loading...</p>
      ) : loadError && list.length === 0 && filteredAuth.length === 0 && filteredScope.length === 0 ? (
        <div role="alert" className="flex flex-col items-start gap-2 px-2.5 py-4">
          <p className="m-0 text-sm text-red-400">{loadError}</p>
          <button type="button" onClick={() => void load()} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-shell-surface-active px-4 text-sm font-medium text-shell-text">
            <RefreshCw size={14} aria-hidden="true" />
            Try again
          </button>
        </div>
      ) : filtered.length === 0 && filteredAuth.length === 0 && filteredScope.length === 0 ? (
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
                  status={`${req.framework} · Asks for access · ${req.created_ts ? relativeTime(req.created_ts) : "just now"}`}
                  icon={ShieldQuestion}
                  selected={selected?.kind === "auth" && selected.id === req.id}
                  onOpen={() => {
                    setAnswerSaved(false);
                    setSelected({ kind: "auth", id: req.id });
                  }}
                />
              </div>
            ))}
          {tab === "pending" &&
            filteredScope.map((req) => (
              <div role="listitem" key={`scope:${req.id}`}>
                <RequestRow
                  id={req.id}
                  name={req.agent_display_name?.trim() || req.canonical_id}
                  status={`${req.canonical_id} · Asks for more rights · ${req.created_ts ? relativeTime(req.created_ts) : "just now"}`}
                  icon={KeyRound}
                  selected={selected?.kind === "scope" && selected.id === req.id}
                  onOpen={() => {
                    setAnswerSaved(false);
                    setSelected({ kind: "scope", id: req.id });
                  }}
                />
              </div>
            ))}
          {filtered.map((d) => (
            <div role="listitem" key={d.id}>
              <DecisionRow
                decision={d}
                selected={selected?.kind === "decision" && selected.id === d.id}
                onOpen={() => {
                  setAnswerSaved(false);
                  setSelected({ kind: "decision", id: d.id });
                }}
                menu={() => [
                  {
                    label: "Open",
                    action: () => {
                      setAnswerSaved(false);
                      setSelected({ kind: "decision", id: d.id });
                    },
                  },
                ]}
              />
            </div>
          ))}
        </div>
      )}
    </SideList>
  );

  const detail = (
    <div className="min-h-0 min-w-0 flex-1 overflow-y-auto px-5 py-5 max-md:px-4">
      {selectedAuth ? (
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
          <section className="flex flex-col gap-2" aria-label="Access requests">
            <h2 className="m-0 text-xs font-semibold uppercase tracking-wide text-shell-text/70">Access requests</h2>
            <ul className="m-0 flex list-none flex-col gap-2 p-0">
              <AuthRequestCard req={selectedAuth} onResolved={() => void load({ silent: true })} />
            </ul>
          </section>
        </div>
      ) : selectedScope ? (
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
          <section className="flex flex-col gap-2" aria-label="Scope requests">
            <h2 className="m-0 text-xs font-semibold uppercase tracking-wide text-shell-text/70">Scope requests</h2>
            <ul className="m-0 flex list-none flex-col gap-2 p-0">
              <ScopeRequestCard req={selectedScope} onResolved={() => void load({ silent: true })} />
            </ul>
          </section>
        </div>
      ) : selectedDecision ? (
        <DecisionDetail key={selectedDecision.id} decision={selectedDecision} onAnswer={answer} onAddNote={addNote} />
      ) : (
        <div className="flex h-full flex-col items-center justify-center gap-2 py-16 text-center">
          <Inbox size={28} className="text-shell-text/40" aria-hidden="true" />
          <p className="m-0 text-sm text-shell-text/70">
            {answerSaved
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
