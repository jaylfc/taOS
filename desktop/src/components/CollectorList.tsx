/** The machines that send their coding sessions, one line each, with Remove. */
import { useCallback, useEffect, useRef, useState } from "react";
import { AddContainer } from "./AddContainer";
import { Button } from "@/components/ui";
import { useDevicesChanged } from "@/lib/devices-changed";

interface Collector {
  collector_id: string;
  machine: string;
  status: string;
  container_id?: string;
  worker?: string;
  reason?: string;
  can_resume?: boolean;
}

const URL = "/api/coding-sessions/collector/credentials";

export function CollectorList() {
  const [items, setItems] = useState<Collector[]>([]);
  const [error, setError] = useState<string | null>(null);

  // Switching this list off would end sessions without checks: how many.
  const [would, setWould] = useState<{ id: string; ending: number } | null>(null);
  const [busy, setBusy] = useState(false);

  const [loadFailed, setLoadFailed] = useState(false);
  const latest = useRef(0);

  const read = useCallback(() => {
    const mine = ++latest.current; // only the newest read may change the list
    fetch(URL)
      .then((res) => (res.ok ? res.json() : Promise.reject()))
      .then((body) => {
        if (mine !== latest.current) return;
        setLoadFailed(false);
        setItems(Array.isArray(body?.collectors) ? body.collectors : []);
      })
      .catch(() => {
        if (mine === latest.current) setLoadFailed(true);
      });
  }, []);
  useEffect(read, [read]);
  useDevicesChanged(read);
  // Online and offline come with no event.
  useEffect(() => {
    const timer = window.setInterval(read, 10_000);
    return () => window.clearInterval(timer);
  }, [read]);

  /** ``agreed``: so many sessions may end. If there are more by now, it asks again. */
  async function remove(c: Collector, agreed?: number) {
    setError(null);
    setBusy(true);
    let failed: string | null = c.container_id
      ? "taOS cannot check right now what runs there. Nothing was changed. Try again."
      : "Could not remove the machine.";
    let ask: typeof would = null;
    try {
      const res = await fetch(
        `${URL}/${encodeURIComponent(c.collector_id)}${agreed === undefined ? "" : `?ending=${agreed}`}`,
        { method: "DELETE" },
      );
      if (res.ok) failed = null;
      else if (res.status === 409) {
        const body = await res.json();
        if (body?.error === "sessions_would_end" && typeof body.ending === "number") {
          ask = { id: c.collector_id, ending: body.ending };
          failed = null;
        }
      } else if (c.container_id && res.status < 500) failed = "Could not switch the machine off.";
    } catch {
      if (c.container_id) failed = "Could not reach taOS. Look at the list before you try again.";
    }
    setWould(ask);
    setError(failed);
    setBusy(false);
    read();
  }

  async function post(url: string, failed: string) {
    setError(null);
    try {
      const res = await fetch(url, { method: "POST" });
      if (!res.ok) throw new Error();
    } catch {
      setError(failed);
    }
    read();
  }
  return (
    <section aria-label="Machines sending coding sessions" className="pt-3 space-y-1">
      {(items.length > 0 || loadFailed) && (
        <h3 className="text-xs font-semibold text-shell-text">Coding sessions from</h3>
      )}
      {loadFailed && (
        <div className="flex items-center justify-between gap-3">
          <p role="alert" className="text-xs text-red-300">
            Could not load the list of machines.
          </p>
          <Button variant="secondary" size="sm" onClick={read}>
            Try again
          </Button>
        </div>
      )}
      {error && (
        <p role="alert" className="text-xs text-red-300">
          {error}
        </p>
      )}
      <ul className="space-y-1">
        {items.map((c) => (
          <li key={c.collector_id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 min-h-9">
            <span className="min-w-0 flex-1 text-xs text-shell-text break-words">
              {c.machine}{" "}
              <span className="text-shell-text-tertiary">{c.status.replace("_", " ")}</span>
              {c.reason && (
                <span className="block text-shell-text-tertiary">{c.reason}</span>
              )}
              {c.status === "suspended" && !c.can_resume && (
                <span className="block text-shell-text-tertiary">An admin has to continue it.</span>
              )}
            </span>
            {c.status === "suspended" && c.can_resume && (
              <Button variant="secondary" size="sm" aria-label={`Continue with ${c.machine}`}
                onClick={() => post(
                  `/api/cluster/workers/${encodeURIComponent(c.worker ?? "")}/containers/${encodeURIComponent(c.container_id ?? c.collector_id)}/resume`,
                  "Could not continue with the container.")}>
                Continue
              </Button>
            )}
            {would?.id === c.collector_id ? (
              <span role="group" aria-label={`Switch off ${c.machine}?`} className="basis-full flex flex-wrap items-center gap-2 pb-1">
                <span className="basis-full text-xs text-shell-text">
                  {would.ending === 1
                    ? "One session without checks runs there and will be ended."
                    : `${would.ending} sessions without checks run there and will be ended.`}
                </span>
                <Button size="sm" disabled={busy} onClick={() => remove(c, would.ending)}>
                  Switch off
                </Button>
                <Button variant="secondary" size="sm" disabled={busy} onClick={() => setWould(null)}>
                  Cancel
                </Button>
              </span>
            ) : c.status === "off" ? (
              <Button variant="secondary" size="sm" aria-label={`Switch on ${c.machine}`}
                onClick={() => post(
                  `/api/coding-sessions/collector/containers/${encodeURIComponent(c.container_id ?? c.collector_id)}/on`,
                  "Could not switch the machine on.")}>
                Switch on
              </Button>
            ) : (
              <Button variant="secondary" size="sm" disabled={busy} onClick={() => remove(c)}
                aria-label={`${c.container_id ? "Switch off" : "Remove"} ${c.machine}`}>
                {c.container_id ? "Switch off" : "Remove"}
              </Button>
            )}
          </li>
        ))}
      </ul>
      <AddContainer onAdded={read} />
    </section>
  );
}
