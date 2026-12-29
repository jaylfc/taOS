import { useState, useEffect, useCallback } from "react";
import { Activity, Bug, Cpu, Loader2, Shield } from "lucide-react";
import { PillButton } from "@/components/look";
import { DANGER_TEXT, FIELD, QUIET_TEXT } from "./look";
import { KIND_FILTERS, fmtCost, fmtMs, type TraceEvent, type OtelSpan } from "./traces/format";
import { TraceRow } from "./traces/TraceRow";

export function AgentTracesPanel({ agentName }: { agentName: string }) {
  const [events, setEvents] = useState<TraceEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [spans, setSpans] = useState<OtelSpan[]>([]);
  const [spansLoading, setSpansLoading] = useState(false);
  const [debug, setDebug] = useState(false);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [kindFilter, setKindFilter] = useState("");
  const [failed, setFailed] = useState(false);

  // Rows of another agent or filter are not "older rows" of this one.
  useEffect(() => {
    setEvents([]);
    setFailed(false);
    setLoading(true);
  }, [agentName, kindFilter]);

  const loadEvents = useCallback(async () => {
    try {
      const kindParam = kindFilter ? `&kind=${encodeURIComponent(kindFilter)}` : "";
      const res = await fetch(
        `/api/agents/${encodeURIComponent(agentName)}/trace?limit=100${kindParam}`,
      );
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      // API returns newest-first; reverse for chronological display.
      setEvents(((data.events ?? []) as TraceEvent[]).reverse());
      setFailed(false);
    } catch {
      // The rows already read stay; the failure is said above them.
      setFailed(true);
    }
    setLoading(false);
  }, [agentName, kindFilter]);

  useEffect(() => {
    loadEvents();
    const interval = setInterval(loadEvents, 10_000);
    return () => clearInterval(interval);
  }, [loadEvents]);

  const loadSpans = useCallback(async (traceId: string) => {
    setSpansLoading(true);
    try {
      const res = await fetch(
        `/api/agents/${encodeURIComponent(agentName)}/otel-spans?trace_id=${encodeURIComponent(traceId)}&limit=200`,
      );
      setSpans(res.ok ? ((await res.json()).spans ?? []) : []);
    } catch {
      setSpans([]);
    }
    setSpansLoading(false);
  }, [agentName]);

  const select = (evt: TraceEvent) => {
    if (selectedId === evt.id) {
      setSelectedId(null);
      setSpans([]);
      return;
    }
    setSelectedId(evt.id);
    if (evt.trace_id) loadSpans(evt.trace_id);
    else setSpans([]);
  };

  const toggleExpand = (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setExpanded((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  // Summary stats (llm_call events only)
  const llmCalls = events.filter((e) => e.kind === "llm_call");
  const totalTokens = llmCalls.reduce((s, e) => s + (e.tokens_in ?? 0) + (e.tokens_out ?? 0), 0);
  const totalCost = llmCalls.reduce((s, e) => s + (e.cost_usd ?? 0), 0);
  const avgLatency =
    llmCalls.length > 0
      ? Math.round(llmCalls.reduce((s, e) => s + (e.duration_ms ?? 0), 0) / llmCalls.length)
      : null;

  // Most-recent reasoning_audit verdict
  const audit = [...events].reverse().find((e) => e.kind === "reasoning_audit");
  const auditVerdict = (audit?.payload as { verdict?: string } | undefined)?.verdict;

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <Loader2 size={20} className="animate-spin text-shell-text-tertiary" />
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full">
      {/* Summary strip */}
      <div className="flex shrink-0 flex-wrap items-center gap-3 border-b border-shell-border px-3 py-2 text-xs text-shell-text/70">
        <span className="flex items-center gap-1">
          <Cpu size={10} className="text-accent-strong" />
          {llmCalls.length} calls
        </span>
        {totalTokens > 0 && (
          <span>{totalTokens.toLocaleString()} tokens</span>
        )}
        {totalCost > 0 && <span>{fmtCost(totalCost)}</span>}
        {avgLatency !== null && <span>avg {fmtMs(avgLatency)}</span>}
        {auditVerdict && (
          <span
            className={`flex items-center gap-0.5 px-1.5 py-0.5 rounded text-xs font-medium ${
              auditVerdict === "pass"
                ? "bg-[var(--color-shell-hue-green)]/20 text-[var(--color-shell-hue-green)]"
                : auditVerdict === "warn"
                  ? "bg-[var(--color-shell-hue-orange)]/20 text-[var(--color-shell-hue-orange)]"
                  : "bg-shell-danger/20 text-[var(--color-shell-hue-red)]"
            }`}
          >
            <Shield size={9} />
            reasoning {auditVerdict}
          </span>
        )}
        <select
          value={kindFilter}
          onChange={(e) => setKindFilter(e.target.value)}
          aria-label="Filter traces by kind"
          className={`${FIELD} ml-auto !w-40`}
        >
          {KIND_FILTERS.map((f) => (
            <option key={f.value} value={f.value}>{f.label}</option>
          ))}
        </select>
        <PillButton
          icon={Bug}
          className={debug ? "text-[var(--color-shell-hue-orange)]" : ""}
          onClick={() => setDebug((d) => !d)}
          title="Toggle debug mode"
          accessibleName="Toggle debug mode"
          aria-pressed={debug}
        >
          Debug
        </PillButton>
      </div>

      {/* Event list */}
      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {failed && (
          <div role="status" className="flex flex-wrap items-center justify-center gap-2 px-2 py-2 text-sm">
            <span className={DANGER_TEXT}>The traces could not be read.</span>
            {events.length > 0 && (
              <span className={QUIET_TEXT}>
                {events.length} {events.length === 1 ? "event" : "events"} shown from before.
              </span>
            )}
            <PillButton onClick={() => void loadEvents()}>Try again</PillButton>
          </div>
        )}
        {events.length === 0 ? (
          !failed && (
          <div className="flex flex-col items-center justify-center h-full text-shell-text-tertiary gap-2">
            <Activity size={24} />
            <p className="text-sm">No traces yet</p>
            <p className="text-xs">Traces appear here as the agent runs</p>
          </div>
          )
        ) : (
          events.map((evt) => (
            <TraceRow
              key={evt.id}
              evt={evt}
              isSelected={selectedId === evt.id}
              isOpen={expanded[evt.id]}
              debug={debug}
              spans={spans}
              spansLoading={spansLoading}
              select={select}
              toggleExpand={toggleExpand}
            />
          ))
        )}
      </div>
    </div>
  );
}
