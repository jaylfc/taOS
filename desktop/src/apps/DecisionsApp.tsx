import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, Inbox, RefreshCw } from "lucide-react";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOsEvents } from "@/hooks/use-os-events";
import { PillTabs, RoundButton, SideList, useCompact, useMenu } from "@/components/look";
import { cn } from "@/lib/utils";
import { serverErrorText } from "./decisions/serverError";
import {
  AuthRequestCard,
  ScopeRequestCard,
  type AuthRequest,
  type ScopeRequest,
} from "./decisions/requestCards";
import type { Decision, TabKey } from "./decisions/types";
import { TAB_LABEL } from "./decisions/types";
import { asDecisionList } from "./decisions/format";
import { DecisionRow } from "./decisions/DecisionRow";
import { DecisionDetail } from "./decisions/DecisionDetail";

const TABS: { id: TabKey; label: string }[] = [
  { id: "pending", label: "Pending" },
  { id: "answered", label: "Archive" },
  { id: "withdrawn", label: "Withdrawn" },
];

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
  const [selectedId, setSelectedId] = useState<string | null>(null);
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

  const list = tab === "pending" ? pending : tab === "answered" ? answered : withdrawn;
  const q = query.trim().toLowerCase();
  const filtered = useMemo(() => {
    if (!q) return list;
    return list.filter((d) => {
      const hay = `${d.question} ${d.from_agent} ${d.project_id ?? ""} ${d.context ?? ""}`.toLowerCase();
      return hay.includes(q);
    });
  }, [list, q]);

  useEffect(() => {
    if (selectedId && !filtered.some((d) => d.id === selectedId)) {
      setSelectedId(filtered[0]?.id ?? null);
    }
  }, [filtered, selectedId]);

  useEffect(() => {
    if (!compact && !selectedId && filtered.length > 0) setSelectedId(filtered[0].id);
  }, [compact, selectedId, filtered]);

  const selected = list.find((d) => d.id === selectedId) ?? null;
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
        <PillTabs id="decisions" label="Decision lists" tabs={tabItems} active={tab} onSelect={(id) => { setTab(id as TabKey); setSelectedId(null); }} className="w-full" />
      </div>
      {stale && <p className="m-0 px-2.5 text-[11px] text-shell-text/70" aria-label="live updates paused">Paused</p>}
      {loading ? (
        <p className="m-0 px-2.5 py-4 text-sm text-shell-text/70">Loading...</p>
      ) : loadError && list.length === 0 ? (
        <div role="alert" className="flex flex-col items-start gap-2 px-2.5 py-4">
          <p className="m-0 text-sm text-red-400">{loadError}</p>
          <button type="button" onClick={() => void load()} className="inline-flex min-h-11 items-center gap-2 rounded-full bg-shell-surface-active px-4 text-sm font-medium text-shell-text">
            <RefreshCw size={14} aria-hidden="true" />
            Try again
          </button>
        </div>
      ) : filtered.length === 0 ? (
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
          {filtered.map((d) => (
            <div role="listitem" key={d.id}>
              <DecisionRow
                decision={d}
                selected={d.id === selectedId}
                onOpen={() => setSelectedId(d.id)}
                menu={() => [{ label: "Open", action: () => setSelectedId(d.id) }]}
              />
            </div>
          ))}
        </div>
      )}
    </SideList>
  );

  const detail = (
    <div className="min-h-0 min-w-0 flex-1 overflow-y-auto px-5 py-5 max-md:px-4">
      {tab === "pending" && (authRequests.length > 0 || scopeRequests.length > 0) && (
        <div className="mx-auto mb-4 flex w-full max-w-3xl flex-col gap-4">
          {authRequests.length > 0 && (
            <section className="flex flex-col gap-2" aria-label="Access requests">
              <h2 className="m-0 text-xs font-semibold uppercase tracking-wide text-shell-text/70">Access requests ({authRequests.length})</h2>
              <ul className="m-0 flex list-none flex-col gap-2 p-0">
                {authRequests.map((req) => (
                  <AuthRequestCard key={req.id} req={req} onResolved={() => void load({ silent: true })} />
                ))}
              </ul>
            </section>
          )}
          {scopeRequests.length > 0 && (
            <section className="flex flex-col gap-2" aria-label="Scope requests">
              <h2 className="m-0 text-xs font-semibold uppercase tracking-wide text-shell-text/70">Scope requests ({scopeRequests.length})</h2>
              <ul className="m-0 flex list-none flex-col gap-2 p-0">
                {scopeRequests.map((req) => (
                  <ScopeRequestCard key={req.id} req={req} onResolved={() => void load({ silent: true })} />
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
      {selected ? (
        <DecisionDetail key={selected.id} decision={selected} onAnswer={answer} onAddNote={addNote} />
      ) : (
        <div className="flex h-full flex-col items-center justify-center gap-2 py-16 text-center">
          <Inbox size={28} className="text-shell-text/40" aria-hidden="true" />
          <p className="m-0 text-sm text-shell-text/70">
            {tab === "pending" ? "Pick a decision to answer it." : "Pick a decision to see its details."}
          </p>
        </div>
      )}
    </div>
  );

  const paneOpen = Boolean(selected);

  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {(!compact || !paneOpen) && side}
      {compact ? (
        paneOpen && (
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="flex shrink-0 items-center gap-2 px-3 pt-3">
              <RoundButton icon={ChevronLeft} label="Back to decisions" onClick={() => setSelectedId(null)} />
              <span className="min-w-0 flex-1 truncate text-sm font-semibold">{selected?.question}</span>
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
