import { useState, useEffect, useCallback, useRef } from "react";
import { Radar, ChevronLeft } from "lucide-react";
import { RoundButton, SideList, useCompact } from "@/components/look";
import { LaneRow } from "./observatory/LaneRow";
import { FleetDetail } from "./observatory/FleetDetail";
import { QueueControls } from "./observatory/QueueControls";
import type { FleetAgent, FleetHealth, PauseState } from "./observatory/types";
import { EMPTY_PAUSE, coerceCap, coerceLaneCaps, QUIET_TEXT } from "./observatory/types";

export function ObservatoryApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [agents, setAgents] = useState<FleetAgent[]>([]);
  const [health, setHealth] = useState<FleetHealth | null>(null);
  const [pause, setPause] = useState<PauseState>(EMPTY_PAUSE);
  const [cap, setCap] = useState<number | null>(null);
  const [laneCaps, setLaneCaps] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [steerError, setSteerError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  // Steer writes under way. The server's pause state and caps are taken over
  // only at 0, so a poll or another write never undoes a value just set.
  const inFlight = useRef(0);

  const load = useCallback(async (opts?: { silent?: boolean }) => {
    if (!opts?.silent) setLoading(true);
    try {
      const [fleetRes, throttleRes] = await Promise.all([
        fetch("/api/observatory/fleet"),
        fetch("/api/observatory/throttle"),
      ]);
      const fleetData = fleetRes.ok ? await fleetRes.json() : null;
      const throttleData = throttleRes.ok ? await throttleRes.json() : null;
      if (fleetData) {
        setAgents(Array.isArray(fleetData.agents) ? fleetData.agents : []);
        setHealth(fleetData.health && typeof fleetData.health === "object" ? fleetData.health : null);
        setLoadError(null);
      } else if (!opts?.silent) {
        setLoadError("Could not load the fleet.");
      }
      if (inFlight.current === 0) {
        if (fleetData) {
          setPause(fleetData.paused && typeof fleetData.paused === "object" ? fleetData.paused : EMPTY_PAUSE);
        }
        if (throttleData) {
          setCap(coerceCap(throttleData?.global));
          setLaneCaps(coerceLaneCaps(throttleData?.lanes));
        }
      }
    } catch {
      if (!opts?.silent) setLoadError("Could not load the fleet. Check the connection and try again.");
    } finally {
      if (!opts?.silent) setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    const id = setInterval(() => { if (inFlight.current === 0) void load({ silent: true }); }, 5000);
    return () => clearInterval(id);
  }, [load]);

  // The first lane opens by itself once. A lane that leaves the fleet closes
  // its page: another lane's switches must not slide under the pointer.
  const opened = useRef(false);
  useEffect(() => {
    if (agents.length === 0) { setSelected(null); return; }
    const first = compact || opened.current ? null : agents[0]!.handle;
    opened.current = true;
    setSelected((cur) => (cur && agents.some((a) => a.handle === cur) ? cur : first));
  }, [agents, compact]);

  // Only the newest write decides about the error line: an earlier, slower
  // answer must not replace its result.
  const steerSeq = useRef(0);
  const postSteer = useCallback(async (url: string, body: object, failMsg: string) => {
    inFlight.current += 1;
    const seq = ++steerSeq.current;
    try {
      const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (seq === steerSeq.current) setSteerError(res.ok ? null : failMsg);
    } catch {
      if (seq === steerSeq.current) setSteerError(failMsg);
    } finally {
      inFlight.current -= 1;
      await load({ silent: true });
    }
  }, [load]);

  const setScope = useCallback(async (scope: string, paused: boolean) => {
    setBusy(scope);
    setPause((prev) => scope === "global" ? { ...prev, global: paused } : { ...prev, lanes: { ...prev.lanes, [scope]: paused } });
    await postSteer("/api/observatory/pause", { scope, paused }, "Could not update the pause state.");
    setBusy(null);
  }, [postSteer]);

  const setGlobalCap = useCallback(async (next: number | null) => {
    setBusy("cap");
    setCap(next);
    await postSteer("/api/observatory/throttle", { scope: "global", max_concurrent: next }, "Could not update the concurrency cap.");
    setBusy(null);
  }, [postSteer]);

  const setLaneCap = useCallback(async (handle: string, next: number | null) => {
    setBusy(`cap:${handle}`);
    setLaneCaps((prev) => { const copy = { ...prev }; if (next == null) delete copy[handle]; else copy[handle] = next; return copy; });
    await postSteer("/api/observatory/throttle", { scope: handle, max_concurrent: next }, `Could not update the cap for ${handle}.`);
    setBusy(null);
  }, [postSteer]);

  const q = query.trim().toLowerCase();
  const shown = q ? agents.filter((a) => `${a.handle} ${a.framework ?? ""} ${a.holds?.title ?? ""} ${a.state}`.toLowerCase().includes(q)) : agents;
  const active = agents.find((a) => a.handle === selected) ?? null;
  const laneCap = active ? laneCaps[active.handle] ?? null : null;

  const menuFor = (a: FleetAgent) => () => {
    const lanePaused = !!pause.lanes[a.handle];
    return [
      { label: "Open", action: () => setSelected(a.handle) },
      { label: lanePaused ? "Resume lane" : "Pause lane", action: () => void setScope(a.handle, !lanePaused), disabled: busy === a.handle },
    ];
  };

  const queue = (
    <QueueControls
      health={health}
      pause={pause}
      cap={cap}
      busy={busy}
      steerError={steerError}
      onDismissError={() => setSteerError(null)}
      onToggleGlobal={() => void setScope("global", !pause.global)}
      onSetGlobalCap={(n) => void setGlobalCap(n)}
    />
  );

  const list = (
    <SideList title="Observatory" query={query} onQueryChange={setQuery} searchLabel="Search lanes" searchPlaceholder="Search">
      {compact && <div className="flex flex-col gap-3 px-1 pb-3">{queue}</div>}
      {loading ? (
        <p className={`px-2.5 py-3 text-sm ${QUIET_TEXT}`}>Loading...</p>
      ) : loadError && agents.length === 0 ? (
        <div role="alert" className="flex flex-col items-start gap-2 px-2.5 py-3">
          <p className="m-0 text-sm font-semibold text-shell-danger">Could not load the fleet.</p>
          <p className={`m-0 text-[13px] ${QUIET_TEXT}`}>Check the connection and try again.</p>
          <button type="button" onClick={() => void load()} className="mt-1 h-9 rounded-full bg-shell-surface-active px-4 text-[13px] font-semibold text-shell-text hover:bg-shell-border-strong max-md:h-11">Try again</button>
        </div>
      ) : agents.length === 0 ? (
        <div className="flex flex-col items-center gap-2 px-2.5 py-10 text-center">
          <Radar size={28} className="text-shell-text-tertiary" aria-hidden="true" />
          <p className="m-0 text-sm text-shell-text-secondary">All lanes idle.</p>
        </div>
      ) : shown.length === 0 ? (
        <p className={`px-2.5 py-3 text-[13px] ${QUIET_TEXT}`}>No lane matches.</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-0.5 overflow-x-hidden p-0" aria-label="Fleet lanes">
          {shown.map((a) => (
            <li key={a.handle + (a.holds?.task_id ?? "")} className="min-w-0 overflow-hidden">
              <LaneRow agent={a} selected={selected === a.handle} paused={!!pause.lanes[a.handle]} onSelect={() => setSelected(a.handle)} menu={menuFor(a)} />
            </li>
          ))}
        </ul>
      )}
    </SideList>
  );

  const detail = (
    <FleetDetail
      agent={active}
      queue={compact ? undefined : queue}
      pause={pause}
      laneCap={laneCap}
      busy={busy}
      onToggleLane={(h, v) => void setScope(h, v)}
      onSetLaneCap={(h, n) => void setLaneCap(h, n)}
    />
  );

  return (
    <div ref={root} className="relative flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {(!compact || !selected) && list}
      {compact ? (
        selected && (
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="flex shrink-0 items-center px-3 pt-3">
              <RoundButton icon={ChevronLeft} label="Back to lanes" onClick={() => setSelected(null)} />
            </div>
            <div className="min-h-0 flex-1 overflow-hidden">{detail}</div>
          </div>
        )
      ) : (
        <main className="min-h-0 min-w-0 flex-1 border-l border-shell-border/60">{detail}</main>
      )}
    </div>
  );
}
