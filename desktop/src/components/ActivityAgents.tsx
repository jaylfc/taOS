/**
 * Which of a person's agents their devices may show at work with each other.
 * One choice for all devices. Every agent is off until its owner says so.
 */
import { useState } from "react";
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

  async function toggle() {
    setOpen(!open);
    if (open) return;
    setError(null);
    try {
      const res = await fetch(URL);
      if (!res.ok) throw new Error(String(res.status));
      setAgents(((await res.json()) as { agents: Agent[] }).agents);
    } catch {
      setAgents(null);
      setError("Could not load your agents.");
    }
  }

  async function change(id: string, shown: boolean) {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`${URL}/${encodeURIComponent(id)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shown }),
      });
      if (!res.ok) throw new Error(String(res.status));
      const next = (await res.json()) as Agent;
      setAgents((all) => (all ?? []).map((a) => (a.canonical_id === id ? { ...a, shown: next.shown } : a)));
    } catch {
      setError("Could not save the change. Nothing was altered on screen.");
    } finally {
      setBusy(false);
    }
  }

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
            Your devices can show who writes to whom, never what. An agent that is off is left out,
            and so is every thread it is in. This is the same for all your devices.
          </p>
          {error && (
            <p role="alert" className="text-xs text-red-300">
              {error}
            </p>
          )}
          {agents === null && !error && <p className="text-xs text-shell-text-tertiary">Loading…</p>}
          {agents?.length === 0 && <p className="text-xs text-shell-text-tertiary">You have no agents yet.</p>}
          <ul className="space-y-1">
            {(agents ?? []).map((a) => (
              <li key={a.canonical_id} className="flex items-center justify-between gap-3 min-h-9">
                <span className="text-xs text-shell-text truncate">{a.name}</span>
                <Switch
                  checked={a.shown}
                  disabled={busy}
                  onCheckedChange={(on: boolean) => change(a.canonical_id, on)}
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
