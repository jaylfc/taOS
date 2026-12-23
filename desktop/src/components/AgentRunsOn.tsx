import { useCallback, useEffect, useState } from "react";
import { useDevicesChanged } from "@/lib/devices-changed";

interface Place {
  name: string;
  container_id: string;
  machine: string;
}
interface Agent {
  id: string;
  name: string;
  container_id: string;
  machine: string;
  set_by: string;
}

const URL = "/api/coding-sessions/collector/agent-links";
const key = (p: { container_id: string; machine: string }) =>
  p.container_id ? `c:${p.container_id}` : p.machine ? `m:${p.machine}` : "";

/** Which machine each agent runs on, so that a device can show its live session. */
export function AgentRunsOn() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [places, setPlaces] = useState<Place[]>([]);
  const [error, setError] = useState<string | null>(null);

  const read = useCallback(() => {
    fetch(URL)
      .then((res) => (res.ok ? res.json() : Promise.reject()))
      .then((body) => {
        setAgents(Array.isArray(body?.agents) ? body.agents : []);
        setPlaces(Array.isArray(body?.places) ? body.places : []);
      })
      .catch(() => {});  // the list above says when taOS cannot be reached
  }, []);
  useEffect(read, [read]);
  useDevicesChanged(read);

  async function choose(agent: Agent, value: string) {
    setError(null);
    const place = places.find((p) => key(p) === value);
    try {
      const res = await fetch(`${URL}/${encodeURIComponent(agent.id)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(place
          ? place.container_id ? { container_id: place.container_id } : { machine: place.machine }
          : {}),
      });
      if (!res.ok) throw new Error();
    } catch {
      setError(`Could not change where ${agent.name} runs.`);
    }
    read();
  }

  if (agents.length === 0 || places.length === 0) return null;
  return (
    <div className="pt-3 space-y-1">
      <h3 className="text-xs font-semibold text-shell-text">Agents run on</h3>
      <p className="text-xs text-shell-text-tertiary">
        Your devices then show an agent's own live session.
      </p>
      {error && <p role="alert" className="text-xs text-red-300">{error}</p>}
      <ul className="space-y-1">
        {agents.map((a) => (
          <li key={a.id}>
            <label className="flex items-center justify-between gap-3 min-h-9 text-xs text-shell-text">
              <span className="min-w-0 break-words">{a.name}</span>
              <select value={key(a)} onChange={(e) => choose(a, e.target.value)}
                className="min-h-9 max-w-[60%] rounded-md bg-shell-surface px-2">
                <option value="">No machine</option>
                {key(a) && !places.some((p) => key(p) === key(a)) && (
                  <option value={key(a)}>A machine that sends nothing now</option>
                )}
                {places.map((p) => <option key={key(p)} value={key(p)}>{p.name}</option>)}
              </select>
            </label>
          </li>
        ))}
      </ul>
    </div>
  );
}
