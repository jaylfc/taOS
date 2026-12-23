/** Starting coding sessions from a paired device: on which machines it may, what was started, and how to stop it. */
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { Card, CardContent } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { useDevicesChanged } from "@/lib/devices-changed";

interface Place {
  id: string;
  name: string;
  on: boolean;
}

async function ask<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) throw new Error(String(res.status));
  return (await res.json()) as T;
}

/** One switch per machine. No machine, no right. */
export function SessionPlaces({ deviceId }: { deviceId: string }) {
  const url = `/api/devices/${encodeURIComponent(deviceId)}/session-places`;
  const [places, setPlaces] = useState<Place[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  // The device on screen: an answer for another one is dropped.
  const shown = useRef(url);
  shown.current = url;

  const read = useCallback(
    (init?: RequestInit) =>
      ask<{ places: Place[] }>(url, init).then((got) => {
        if (shown.current === url) setPlaces(Array.isArray(got.places) ? got.places : []);
      }),
    [url],
  );
  useEffect(() => {
    setPlaces([]);
    setError(false);
    read().catch(() => {}); // an older taOS cannot do this: show nothing
  }, [read]);
  useDevicesChanged(useCallback(() => void read().catch(() => {}), [read]));

  async function change(id: string, on: boolean) {
    setBusy(true);
    setError(false);
    const wanted = places.filter((p) => (p.id === id ? on : p.on)).map((p) => p.id);
    try {
      await read({
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ places: wanted }),
      });
    } catch {
      if (shown.current === url) setError(true);
    } finally {
      setBusy(false);
    }
  }

  if (places.length === 0) return null;
  return (
    <Card className="p-4">
      <CardContent className="p-0">
        <fieldset className="space-y-1" disabled={busy}>
          <legend className="text-xs font-semibold text-shell-text">Start coding sessions on</legend>
          <p className="text-xs text-shell-text-secondary">
            Whoever holds this device can then start sessions there. Risky ones ask for the device PIN.
          </p>
          {error && (
            <p role="alert" className="text-xs text-red-300">
              Could not save the change. Nothing was altered on screen.
            </p>
          )}
          <ul className="space-y-1">
            {places.map(({ id, name, on }) => (
              <li key={id} className="flex items-center justify-between gap-3 min-h-9">
                <span className="text-xs text-shell-text">{name}</span>
                <Switch
                  checked={on}
                  disabled={busy}
                  onCheckedChange={(value: boolean) => change(id, value)}
                  aria-label={`Start coding sessions on ${name}`}
                />
              </li>
            ))}
          </ul>
        </fieldset>
      </CardContent>
    </Card>
  );
}

interface Start {
  id: string;
  place_name: string;
  device_name: string;
  tool_name: string;
  mode_name: string;
  risky: boolean;
  state: string;
  error: string;
  made_at: number;
  others_may_run: boolean;
  ending?: string;
}

const OVER = ["failed", "ended"];
const STATES: Record<string, string> = {
  waiting: "Waiting for the machine",
  handed: "Starting",
  started: "Started",
  "at-computer": "Waiting for you at the computer",
  unknown: "No answer from the machine",
};

function says(s: Start): string {
  if (s.state === "failed") return s.error ? `Not started: ${s.error}` : "Not started";
  if (s.state === "ended") return s.others_may_run ? "Ended. Programs it started may still run" : "Ended";
  if (s.ending === "unknown") return "Cannot be confirmed as ended. Look at the computer";
  if (s.ending) return "Ending, not confirmed yet";
  return STATES[s.state] ?? s.state;
}

/** What paired devices started. A device cannot remove anything from it. */
export function SessionStarts() {
  const [starts, setStarts] = useState<Start[]>([]);
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  const read = useCallback(
    () =>
      ask<{ starts: Start[] }>("/api/session-starts").then((got) =>
        setStarts(Array.isArray(got.starts) ? got.starts : []),
      ),
    [],
  );
  const running = starts.some((s) => !OVER.includes(s.state));
  useEffect(() => {
    read().catch(() => {});
    const again = setInterval(() => void read().catch(() => {}), running ? 5000 : 30000);
    return () => clearInterval(again);
  }, [read, running]);

  async function act(path: string) {
    setBusy(true);
    setError(false);
    try {
      await ask(`/api/session-starts/${path}`, { method: "POST" });
      setSure(false);
      await read();
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  if (starts.length === 0) return null;
  return (
    <section aria-label="Started from devices" className="pt-3 space-y-1">
      <h3 className="text-xs font-semibold text-shell-text">Started from devices</h3>
      {error && (
        <p role="alert" className="text-xs text-red-300">
          That did not work. Try again.
        </p>
      )}
      <ul className="space-y-1 max-h-64 overflow-y-auto">
        {starts.map((s) => (
          <li key={s.id} className="flex items-center justify-between gap-3 min-h-9">
            <div className="min-w-0">
              <p className="text-xs text-shell-text truncate">
                {s.tool_name} on {s.place_name}
                <span className={s.risky ? "text-amber-300" : "text-shell-text-secondary"}> · {s.mode_name}</span>
              </p>
              <p className="text-xs text-shell-text-secondary">
                {says(s)} · {s.device_name}, {new Date(s.made_at * 1000).toLocaleString()}
              </p>
            </div>
            {!OVER.includes(s.state) && (
              <Button
                variant="secondary"
                size="sm"
                disabled={busy || s.ending === "asked"}
                aria-label={`End ${s.tool_name} on ${s.place_name}`}
                onClick={() => act(`${encodeURIComponent(s.id)}/end`)}
              >
                End
              </Button>
            )}
          </li>
        ))}
      </ul>
      {sure ? (
        <div className="flex items-center gap-2">
          <span className="text-xs text-shell-text">End them all, and no device may start any more?</span>
          <Button size="sm" disabled={busy} onClick={() => act("stop-all")}>
            Yes, stop
          </Button>
          <Button variant="secondary" size="sm" disabled={busy} onClick={() => setSure(false)}>
            Cancel
          </Button>
        </div>
      ) : (
        <Button variant="secondary" size="sm" onClick={() => setSure(true)}>
          End all and stop starting
        </Button>
      )}
    </section>
  );
}
