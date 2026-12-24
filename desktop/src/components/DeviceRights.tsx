/**
 * What one paired device may do, with a switch for each right. Only the
 * signed-in owner of the device can read or change them.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityAgents } from "@/components/ActivityAgents";
import { Card, CardContent } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { useDevicesChanged } from "@/lib/devices-changed";

export { useDevicesChanged };
export { CollectorList } from "@/components/CollectorList";

const LABELS: Record<string, string> = {
  "agents:read": "See your agents",
  "decisions:answer": "Answer questions",
  "sessions:read": "See your coding sessions",
  "sessions:content": "Read what is written in your coding sessions",
  "sessions:steps": "See full commands and their output",
  "tasks:read": "See your tasks",
  "activity:read": "See which AI models your agents use",
};

/** What a person should know before switching a right on. */
const WARNINGS: Record<string, string> = {
  "sessions:content": "Shows what you and your agents wrote. That can include passwords.",
  "sessions:steps":
    "Shows full commands and what they printed. That often includes passwords and keys. Works only together with reading your coding sessions.",
};

function RightName({ right }: { right: string }) {
  return (
    <span className="text-xs text-shell-text">
      {LABELS[right] ?? right}
      {WARNINGS[right] && (
        <span id={warningId(right)} className="block text-shell-text-secondary">
          {WARNINGS[right]}
        </span>
      )}
    </span>
  );
}

const warningId = (right: string) => `device-right-warning-${right.replace(":", "-")}`;
const describedBy = (right: string) => (WARNINGS[right] ? warningId(right) : undefined);

interface Right {
  right: string;
  on: boolean;
}

const LOAD_FAILED = "Could not load what this device may do.";

export function DeviceRights({ deviceId }: { deviceId: string }) {
  const [rights, setRights] = useState<Right[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const url = `/api/devices/${encodeURIComponent(deviceId)}/rights`;
  // One per visit to a device: an answer from an earlier one is dropped.
  const visit = useRef(0);
  // Counts saves: a re-read that started before one is stale.
  const saves = useRef(0);

  const read = useCallback(
    async (init?: RequestInit) => {
      const res = await fetch(url, init);
      if (!res.ok) throw new Error(String(res.status));
      return ((await res.json()) as { rights: Right[] }).rights;
    },
    [url],
  );

  useEffect(() => {
    let current = true;
    visit.current++;
    setRights(null);
    setError(null);
    setBusy(null);
    read().then(
      (r) => current && setRights(r),
      () => current && setError(LOAD_FAILED),
    );
    return () => {
      current = false;
    };
  }, [read]);

  const reread = useCallback(() => {
    // A removed device answers 404: the list it is in drops it by itself.
    const mine = visit.current;
    const saved = saves.current;
    read().then(
      (r) => visit.current === mine && saves.current === saved && setRights(r),
      () => {},
    );
  }, [read]);
  useDevicesChanged(reread);

  async function change(right: string, enabled: boolean) {
    const mine = visit.current;
    setBusy(right);
    setError(null);
    try {
      const next = await read({
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ right, enabled }),
      });
      saves.current++;
      if (visit.current === mine) setRights(next);
    } catch {
      if (visit.current === mine) setError("Could not save the change. Nothing was altered on screen.");
    } finally {
      if (visit.current === mine) setBusy(null);
    }
  }

  return (
    <Card className="p-4">
      <CardContent className="p-0 space-y-2">
        <h3 className="text-xs font-semibold text-shell-text">What it may do</h3>
      {/* a later reread that worked outdates the load error */}
      {error && !(rights && error === LOAD_FAILED) && (
        <p role="alert" className="text-xs text-red-300">
          {error}
        </p>
      )}
      {rights === null && !error && (
        <p className="text-xs text-shell-text-tertiary">Loading…</p>
      )}
      <ul className="space-y-1">
        {(rights ?? []).map(({ right, on }) => (
          <li key={right} className="flex items-center justify-between gap-3 min-h-9">
            <RightName right={right} />
            <Switch
              checked={on}
              disabled={busy !== null}
              onCheckedChange={(value: boolean) => change(right, value)}
              aria-label={LABELS[right] ?? right}
              aria-describedby={describedBy(right)}
            />
          </li>
        ))}
      </ul>
      <ActivityAgents />
      </CardContent>
    </Card>
  );
}

/** Rights a person may add while approving a pairing request. */
const ASKABLE = ["sessions:read", "sessions:content", "tasks:read", "activity:read"];

export function PairingRights({
  chosen,
  onChange,
  disabled,
}: {
  chosen: string[];
  onChange: (rights: string[]) => void;
  disabled?: boolean;
}) {
  return (
    <fieldset className="mt-2 space-y-1" disabled={disabled}>
      <legend className="text-xs font-semibold text-shell-text">What this device may do</legend>
      <p className="text-xs text-shell-text-secondary">
        If you approve, it can see your agents and answer questions. The rest is off unless you
        switch it on here.
      </p>
      <ul className="space-y-1">
        {ASKABLE.map((right) => (
          <li key={right} className="flex items-center justify-between gap-3 min-h-9">
            <RightName right={right} />
            <Switch
              checked={chosen.includes(right)}
              disabled={disabled}
              onCheckedChange={(on: boolean) =>
                onChange(on ? [...chosen, right] : chosen.filter((r) => r !== right))
              }
              aria-label={LABELS[right]}
              aria-describedby={describedBy(right)}
            />
          </li>
        ))}
      </ul>
    </fieldset>
  );
}
