import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { useDevicesChanged } from "@/lib/devices-changed";

interface Place {
  name: string;
  container_id: string;
  machine: string;
  /** The folders to choose from, when several sessions run there. */
  projects?: string[];
}
interface Agent {
  id: string;
  name: string;
  container_id: string;
  machine: string;
  project?: string;
  set_by: string;
}

const URL = "/api/coding-sessions/collector/agent-links";
const machineKey = (p: { container_id: string; machine: string }) =>
  p.container_id ? `c:${p.container_id}` : p.machine ? `m:${p.machine}` : "";
// A folder name has no slash.
const key = (p: { container_id: string; machine: string; project?: string }) =>
  machineKey(p) + (p.project ? `/${p.project}` : "");
interface Choice extends Omit<Place, "projects"> {
  project: string;
}
/** Every machine, and each folder on one where several sessions run. */
function choices(places: Place[], now: Agent): Choice[] {
  return places.flatMap(({ projects = [], ...place }) => {
    const mine = now.project && machineKey(now) === machineKey(place) && !projects.includes(now.project);
    return ["", ...projects, ...(mine ? [now.project!] : [])].map((project) => ({
      ...place,
      project,
      name: project ? `${place.name}, ${project}` : place.name,
    }));
  });
}

/** Which machine each agent runs on, so that a device can show its live session. */
export function AgentRunsOn() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [places, setPlaces] = useState<Place[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [loadFailed, setLoadFailed] = useState(false);
  const latest = useRef(0);
  const settled = useRef(0);

  const read = useCallback(() => {
    const mine = ++latest.current; // only the newest read may change the page
    // A read that never answers would stop the next ones: it ends after half a minute.
    fetch(URL, { signal: AbortSignal.timeout(30_000) })
      .then((res) => (res.ok ? res.json() : Promise.reject()))
      .then((body) => {
        if (mine !== latest.current) return;
        setLoadFailed(false);
        setAgents(Array.isArray(body?.agents) ? body.agents : []);
        setPlaces(Array.isArray(body?.places) ? body.places : []);
      })
      .catch(() => {
        if (mine === latest.current) setLoadFailed(true);
      })
      .finally(() => {
        if (mine === latest.current) settled.current = mine;
      });
  }, []);
  useEffect(read, [read]);
  useDevicesChanged(read);
  // A session that begins or ends comes with no event, and changes the folders to choose from.
  useEffect(() => {
    // Not while a read is on its way: a new one would throw away the answer of a slow controller each time.
    const timer = window.setInterval(() => {
      if (settled.current === latest.current) read();
    }, 10_000);
    return () => window.clearInterval(timer);
  }, [read]);

  async function choose(agent: Agent, value: string) {
    setError(null);
    const place = choices(places, agent).find((p) => key(p) === value);
    try {
      const res = await fetch(`${URL}/${encodeURIComponent(agent.id)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(place
          ? {
              ...(place.container_id ? { container_id: place.container_id } : { machine: place.machine }),
              ...(place.project ? { project: place.project } : {}),
            }
          : {}),
      });
      if (!res.ok) throw new Error();
    } catch {
      setError(`Could not change where ${agent.name} runs.`);
    }
    read();
  }

  const failure = loadFailed && (
    <div className="flex items-center justify-between gap-3">
      <p role="alert" className="text-xs text-red-300">
        Could not load where your agents run.
      </p>
      <Button variant="secondary" size="sm" aria-label="Load again where agents run" onClick={read}>
        Try again
      </Button>
    </div>
  );
  if (agents.length === 0 || places.length === 0) return failure || null;
  return (
    <div className="pt-3 space-y-1">
      <h3 className="text-xs font-semibold text-shell-text">Agents run on</h3>
      <p className="text-xs text-shell-text-tertiary">
        Your devices then show an agent's own live session. When several agents share a machine,
        choose the folder each one works in.
      </p>
      {failure}
      {error && <p role="alert" className="text-xs text-red-300">{error}</p>}
      <ul className="space-y-1">
        {agents.map((a) => (
          <li key={a.id}>
            <label className="flex items-center justify-between gap-3 min-h-9 text-xs text-shell-text">
              <span className="min-w-0 break-words">{a.name}</span>
              <select value={key(a)} onChange={(e) => choose(a, e.target.value)}
                className="min-h-9 max-w-[60%] rounded-md bg-shell-surface px-2">
                <option value="">No machine</option>
                {key(a) && !choices(places, a).some((p) => key(p) === key(a)) && (
                  <option value={key(a)}>A machine that sends nothing now</option>
                )}
                {choices(places, a).map((p) => <option key={key(p)} value={key(p)}>{p.name}</option>)}
              </select>
            </label>
          </li>
        ))}
      </ul>
    </div>
  );
}
