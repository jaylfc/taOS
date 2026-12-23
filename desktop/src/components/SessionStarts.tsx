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
  state?: string;
  missing?: string;
}

const LACKS: Record<string, string> = {
  systemd: "systemd is missing",
  python3: "Python 3.11 or newer is missing",
  openssl: "OpenSSL 3 is missing",
  person: "the recorded user or their home folder is not there",
  tuiui: "tuiui is not installed for this user",
  folders: "someone other than root can write to a system folder",
  "user-bus": "the user's own services do not run (dbus-user-session)",
  service: "the program was installed but does not start",
  transfer: "the program did not arrive whole",
  unfinished: "the setup did not finish",
};

/** Why a ticked machine is not ready, or nothing. */
function stands({ on, state, missing }: Place): string {
  if (state === "off") return "Its list of coding sessions is switched off, so nothing can be started there";
  if (!on) return "";
  switch (state) {
    case "setting-up":
      return "Being set up";
    case "offline":
      return "Not reachable right now";
    case "root-step":
      return "Someone with root has to run the setup on its host again";
    case "no-room":
      return "Too many containers on that host. Switch off the list of one you do not need";
    case "setup-refused":
      return `Cannot be set up: ${LACKS[missing ?? ""] ?? "something is missing there"}. taOS tries again by itself`;
    default:
      return ""; // ready, or an older taOS that does not say
  }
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
  const latest = useRef(0); // only the newest request may change the list

  const read = useCallback(
    (init?: RequestInit) => {
      const mine = ++latest.current;
      return ask<{ places: Place[] }>(url, init).then((got) => {
        if (shown.current === url && mine === latest.current) setPlaces(Array.isArray(got.places) ? got.places : []);
      });
    },
    [url],
  );
  useEffect(() => {
    setPlaces([]);
    setError(false);
    read().catch(() => {}); // an older taOS cannot do this: show nothing
  }, [read]);
  useDevicesChanged(useCallback(() => void read().catch(() => {}), [read]));
  // Being set up, ready and out of reach come with no event.
  const ticked = places.some((p) => p.on && p.state);
  const waits = places.some((p) => p.on && p.state && p.state !== "ready");
  useEffect(() => {
    if (!ticked || busy) return;
    const again = setInterval(() => void read().catch(() => {}), waits ? 5000 : 30000);
    return () => clearInterval(again);
  }, [read, ticked, waits, busy]);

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
            {places.map((place) => (
              <li key={place.id} className="flex items-center justify-between gap-3 min-h-9">
                <span className="min-w-0 text-xs text-shell-text break-words">
                  {place.name}
                  {stands(place) && <span className="block text-shell-text-secondary">{stands(place)}</span>}
                </span>
                <Switch
                  checked={place.on}
                  disabled={busy}
                  onCheckedChange={(value: boolean) => change(place.id, value)}
                  aria-label={`Start coding sessions on ${place.name}`}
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
  unreachable?: boolean;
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
  if (s.state === "ended") {
    const how = s.error ? s.error.charAt(0).toUpperCase() + s.error.slice(1) : "Ended";
    return s.others_may_run ? `${how}. Programs it started may still run` : how;
  }
  if (s.unreachable) return "taOS no longer reaches this container, so it cannot confirm the end. Stopping the container is the sure way";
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
      <ul className="space-y-2 max-h-64 overflow-y-auto">
        {starts.map((s) => (
          <li key={s.id} className="flex items-center justify-between gap-3 min-h-9">
            <div className="min-w-0">
              <p className="text-xs text-shell-text truncate">
                {s.tool_name} on {s.place_name}
              </p>
              {/* Not on the line above: a long name would cut it off. */}
              <p className="text-xs text-shell-text-secondary">
                <span className={s.risky ? "text-amber-300" : undefined}>{s.mode_name}</span> · {says(s)}
              </p>
              <p className="text-xs text-shell-text-tertiary">
                {s.device_name}, {new Date(s.made_at * 1000).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" })}
              </p>
            </div>
            {!OVER.includes(s.state) && !s.unreachable && (
              <Button
                variant="secondary"
                size="sm"
                disabled={busy || s.ending === "asked"}
                aria-label={`End ${s.tool_name} on ${s.place_name}, ${s.mode_name}`}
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
