import { useCallback, useEffect, useState } from "react";
import { Monitor, Smartphone } from "lucide-react";
import { Dialog, PillButton } from "@/components/look";
import { Group, Loading, Problem, Row } from "./parts";
import { isObject, useRead } from "./use-read";
import { isHere, loadComputers, type Computers } from "@/lib/machines";

interface Device {
  id: string;
  name: string;
  kind: "worker" | "device";
  signed_in_since: string | null;
  last_sign_in: string | null;
  active: boolean;
}

function lastUsedLine(iso: string | null): string {
  if (!iso) return "Not used yet";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "Not used yet";
  const month = new Intl.DateTimeFormat(undefined, { month: "long" }).format(d);
  return `Last used on ${d.getDate()} ${month}`;
}

function deviceLine(device: Device): string {
  if (device.active) return "Signed in now";
  return lastUsedLine(device.last_sign_in);
}

export function SignedInDevices() {
  // Asked once: Settings asks the server nothing while it is only open.
  const [computers, setComputers] = useState<Computers | null>(null);
  useEffect(() => {
    let gone = false;
    void loadComputers().then((c) => { if (!gone) setComputers(c); });
    return () => { gone = true; };
  }, []);
  const { data, failed, busy, reload, set } = useRead("/api/settings/signed-in-devices", (b) => {
    if (!isObject(b) || !Array.isArray(b.devices)) return null;
    const out: Device[] = [];
    for (const r of b.devices) {
      if (!isObject(r)) continue;
      if (typeof r.id !== "string" || typeof r.name !== "string") continue;
      out.push({
        id: r.id,
        name: r.name,
        kind: r.kind === "worker" ? "worker" : "device",
        signed_in_since: typeof r.signed_in_since === "string" ? r.signed_in_since : null,
        last_sign_in: typeof r.last_sign_in === "string" ? r.last_sign_in : null,
        active: r.active === true,
      });
    }
    return out;
  });
  const [status, setStatus] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<Device | null>(null);
  const [busyIds, setBusyIds] = useState<Set<string>>(new Set());
  const [errors, setErrors] = useState<Record<string, string>>({});

  const remove = useCallback(async (device: Device) => {
    if (busyIds.has(device.id)) return;
    // The question on screen may be about another device by now.
    const closeFor = (id: string) => setConfirming((c) => (c?.id === id ? null : c));
    setBusyIds((prev) => new Set(prev).add(device.id));
    setErrors((prev) => {
      const next = { ...prev };
      delete next[device.id];
      return next;
    });
    try {
      const res = await fetch(`/api/settings/signed-in-devices/${encodeURIComponent(device.id)}`, {
        method: "DELETE",
        credentials: "include",
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        // The answer to an earlier try got lost: the device is out already.
        if (res.status === 404 && body?.error === "not_found") {
          set((prev) => (prev ? prev.filter((d) => d.id !== device.id) : []));
          closeFor(device.id);
          setStatus(`${device.name} is signed out already.`);
          return;
        }
        throw new Error(typeof body?.detail === "string" ? `Could not remove ${device.name}: ${body.detail}.` : `Could not remove ${device.name}.`);
      }
      set((prev) => (prev ? prev.filter((d) => d.id !== device.id) : []));
      const answer = await res.json().catch(() => null);
      closeFor(device.id);
      setStatus(isObject(answer) && answer.unpaired === true
        ? `${device.name} is signed out. To use it again, pair it again.`
        : `${device.name} is signed out. To use it again, approve it again.`);
    } catch (err) {
      setErrors((prev) => ({
        ...prev,
        [device.id]: err instanceof Error ? err.message : "Could not remove.",
      }));
      closeFor(device.id);
    } finally {
      setBusyIds((prev) => {
        const next = new Set(prev);
        next.delete(device.id);
        return next;
      });
    }
  }, [busyIds, set]);

  const devices = data ?? [];
  const isBusy = (id: string) => busyIds.has(id);

  return (
    <section aria-label="Signed-in devices">
      {failed && (
        <Problem role="status" onRetry={reload}>Could not read the signed-in devices.</Problem>
      )}
      {!data && busy && !failed && <Loading />}
      <Group title="Signed-in devices">
        {devices.map((device) => {
          const here = computers !== null && isHere({ device_id: device.id }, computers);
          return (
            <Row
              key={device.id}
              icon={device.kind === "worker" ? <Monitor aria-hidden="true" size={18} /> : <Smartphone aria-hidden="true" size={18} />}
              title={device.name}
              hint={(
                <>
                  <span className="block">{deviceLine(device)}</span>
                  {device.kind === "worker" && <span className="block">Also works for your cluster</span>}
                  {here && <span className="block">This device</span>}
                  {errors[device.id] && (
                    <Problem onRetry={() => void remove(device)}>{errors[device.id]}</Problem>
                  )}
                </>
              )}
            >
              <PillButton
                danger
                accessibleName={`Remove ${device.name}`}
                disabled={isBusy(device.id)}
                onClick={() => setConfirming(device)}
              >
                Remove
              </PillButton>
            </Row>
          );
        })}
        {devices.length === 0 && !failed && !busy && (
          <>
            <p className="m-0 text-sm text-shell-text/70">No other device is signed in.</p>
            <p className="m-0 text-[13px] text-shell-text/70">Pair a phone or computer and it signs you in to every app once.</p>
          </>
        )}
      </Group>
      {status && <p role="status" className="m-0 text-sm text-shell-text/70">{status}</p>}
      {confirming && (
        <Dialog
          title={`Remove ${confirming.name}?`}
          busy={isBusy(confirming.id)}
          onClose={() => { if (!isBusy(confirming.id)) setConfirming(null); }}
          actions={(
            <>
              <PillButton onClick={() => setConfirming(null)} disabled={isBusy(confirming.id)}>Cancel</PillButton>
              <PillButton danger disabled={isBusy(confirming.id)} onClick={() => void remove(confirming)}>
                {isBusy(confirming.id) ? "Removing..." : "Remove"}
              </PillButton>
            </>
          )}
        >
          <p className="m-0 text-sm [overflow-wrap:anywhere]">
            {confirming.kind === "worker"
              ? "It is signed out at once and goes on working for your cluster. The next time somebody signs in there, you are asked again."
              : "It is signed out at once. To use it again, approve it again. It may have to be paired again first."}
          </p>
        </Dialog>
      )}
    </section>
  );
}
