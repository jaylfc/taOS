/** The machines that send their coding sessions, one line each, with Remove. */
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { useDevicesChanged } from "@/lib/devices-changed";

interface Collector {
  collector_id: string;
  machine: string;
  status: string;
}

const URL = "/api/coding-sessions/collector/credentials";

export function CollectorList() {
  const [items, setItems] = useState<Collector[]>([]);
  const [error, setError] = useState<string | null>(null);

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

  async function remove(id: string) {
    setError(null);
    try {
      const res = await fetch(`${URL}/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (!res.ok) throw new Error();
    } catch {
      setError("Could not remove the machine.");
    }
    read();
  }

  if (items.length === 0 && !loadFailed) return null;
  return (
    <section aria-label="Machines sending coding sessions" className="pt-3 space-y-1">
      <h3 className="text-xs font-semibold text-shell-text">Coding sessions from</h3>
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
          <li key={c.collector_id} className="flex items-center justify-between gap-3 min-h-9">
            <span className="text-xs text-shell-text truncate">
              {c.machine} <span className="text-shell-text-tertiary">{c.status.replace("_", " ")}</span>
            </span>
            <Button variant="secondary" size="sm" onClick={() => remove(c.collector_id)}
              aria-label={`Remove ${c.machine}`}>
              Remove
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
