/**
 * Which of a person's agents their devices may show at work with each other.
 * One choice for all devices. Every agent is off until its owner says so.
 */
import { useRef, useState } from "react";
import { Switch } from "@/components/ui/switch";

interface Agent {
  canonical_id: string;
  name: string;
  shown: boolean;
}

const URL = "/api/activity/agents";

export function ActivityAgents() {
  const [open, setOpen] = useState(false);
  const [agents, setAgents] = useState<Agent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);

  async function toggle() {
    setOpen(!open);
    if (open) return;
    setError(null);
    const mine = ++latest.current; // only the newest read or saved switch may change the list
    try {
      const res = await fetch(URL);
      if (!res.ok) throw new Error(String(res.status));
      const read = ((await res.json()) as { agents: Agent[] }).agents;
      if (mine === latest.current) setAgents(read);
    } catch {
      if (mine !== latest.current) return;
      setAgents(null);
      setError("Could not load your agents.");
    }
  }

  async function change(ids: string[], shown: boolean) {
    setBusy(true);
    setError(null);
    try {
      for (const id of ids) {
        const res = await fetch(`${URL}/${encodeURIComponent(id)}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ shown }),
        });
        if (!res.ok) throw new Error(String(res.status));
        const next = (await res.json()) as Agent;
        latest.current++; // a list that was asked for before this is older
        setAgents((all) => (all ?? []).map((a) => (a.canonical_id === id ? { ...a, shown: next.shown } : a)));
      }
    } catch {
      setError("Could not save every change. The switches show what is saved.");
    } finally {
      setBusy(false);
    }
  }

  const allShown = !!agents?.length && agents.every((a) => a.shown);

  return (
    <div className="pt-2 border-t border-shell-border">
      <button
        type="button"
        aria-expanded={open}
        onClick={toggle}
        className="w-full min-h-9 text-left text-xs font-semibold text-shell-text"
      >
        Agents shown at work with each other
      </button>
      {open && (
        <>
          <p className="text-xs text-shell-text-secondary">
            Your devices can show which of your agents write to each other and in which thread, never what. An agent that is off is left out
            with all it writes; the others in its threads are still shown. This is the same for all your devices.
          </p>
          {error && (
            <p role="alert" className="text-xs text-red-300">
              {error}
            </p>
          )}
          {agents === null && !error && <p className="text-xs text-shell-text-tertiary">Loading…</p>}
          {agents?.length === 0 && <p className="text-xs text-shell-text-tertiary">You have no agents yet.</p>}
          {!!agents?.length && (
            <div className="flex items-center justify-between gap-3 min-h-9">
              <span className="text-xs text-shell-text truncate">All agents</span>
              <Switch
                checked={allShown}
                disabled={busy}
                onCheckedChange={(on: boolean) =>
                  change(agents.filter((a) => a.shown !== on).map((a) => a.canonical_id), on)
                }
                aria-label="Show all agents"
              />
            </div>
          )}
          <ul className="space-y-1">
            {(agents ?? []).map((a) => (
              <li key={a.canonical_id} className="flex items-center justify-between gap-3 min-h-9">
                <span className="text-xs text-shell-text truncate">{a.name}</span>
                <Switch
                  checked={a.shown}
                  disabled={busy}
                  onCheckedChange={(on: boolean) => change([a.canonical_id], on)}
                  aria-label={`Show ${a.name}`}
                />
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
