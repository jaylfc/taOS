import { useCallback, useEffect, useRef, useState } from "react";
import { Bluetooth, Loader2 } from "lucide-react";
import { Button } from "@/components/ui";
import type { BleScanDevice } from "@/lib/cluster";
import { BleSignalIcon } from "./parts";

/** Lives in the dialog, not in the panel: a pairing goes on while the other tab is open. */
export function useBluetoothPairing({ showToast, fetchWorkers, onPaired }: {
  showToast: (msg: string) => void;
  fetchWorkers: () => void;
  onPaired: () => void;
}) {
  const [bleDevices, setBleDevices] = useState<BleScanDevice[]>([]);
  const [bleScanning, setBleScanning] = useState(false);
  const [bleScanned, setBleScanned] = useState(false);
  const [bleScanError, setBleScanError] = useState<"unavailable" | "error" | null>(null);
  const [pairSession, setPairSession] = useState<{
    session: string; code: string; board_id: string; name: string;
  } | null>(null);
  const [pairStarting, setPairStarting] = useState(false);
  const [pairConfirming, setPairConfirming] = useState(false);
  const [pairError, setPairError] = useState<string | null>(null);
  const [labelPin, setLabelPin] = useState("");
  const [pinRequired, setPinRequired] = useState(false);
  const pairCodeRef = useRef<HTMLDivElement>(null);

  useEffect(() => { if (pairSession && pairCodeRef.current) pairCodeRef.current.focus(); }, [pairSession]);

  const handleBleScan = useCallback(async () => {
    setBleScanning(true);
    setBleScanError(null);
    try {
      const res = await fetch("/api/cluster/ble/scan?seconds=6", { headers: { Accept: "application/json" } });
      if (res.status === 503) { setBleScanError("unavailable"); setBleDevices([]); }
      else if (res.ok) { const json = await res.json(); setBleDevices(Array.isArray(json?.devices) ? (json.devices as BleScanDevice[]) : []); }
      else { setBleScanError("error"); setBleDevices([]); }
    } catch { setBleScanError("error"); setBleDevices([]); }
    setBleScanned(true);
    setBleScanning(false);
  }, []);

  const cancelBlePairSession = useCallback((session: string) => {
    fetch("/api/cluster/ble/pair/cancel", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session }),
    }).catch(() => { /* fire and forget */ });
  }, []);

  const handleBlePairStart = useCallback(async (device: BleScanDevice) => {
    setPairStarting(true);
    setPairError(null);
    try {
      const res = await fetch("/api/cluster/ble/pair/start", {
        method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ address: device.address }),
      });
      if (res.ok) {
        const json = await res.json();
        setLabelPin("");
        setPairSession({ session: json.session, code: json.code, board_id: json.board_id, name: json.name });
        setPinRequired(json.pin_required ?? false);
      } else if (res.status === 409) {
        setPairError("This device isn't pairable right now. It may already be paired, or be pausing after failed attempts. Wait a minute and try again.");
      } else if (res.status === 504) { setPairError("The device stopped responding."); }
      else if (res.status === 429) { setPairError("Another pairing is in progress."); }
      else { const j = await res.json().catch(() => ({})); setPairError(j?.error ? String(j.error) : `Pairing failed (${res.status})`); }
    } catch (e) { setPairError(e instanceof Error ? e.message : "Network error"); }
    setPairStarting(false);
  }, []);

  const handleBlePairConfirm = useCallback(async () => {
    if (!pairSession) return;
    setPairConfirming(true);
    setPairError(null);
    try {
      const body = JSON.stringify({ session: pairSession.session, ...(labelPin.trim() ? { label_pin: labelPin.trim() } : {}) });
      const res = await fetch("/api/cluster/ble/pair/confirm", {
        method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body,
      });
      if (res.ok) {
        const json = await res.json();
        showToast(`Device "${json?.node?.name ?? pairSession.name}" paired`);
        setPairSession(null); setLabelPin(""); setPinRequired(false); onPaired();
        setBleDevices([]); setBleScanned(false); fetchWorkers();
      } else if (res.status === 404) { setPairError("Pairing timed out, start again."); }
      else if (res.status === 502) { const j = await res.json().catch(() => ({})); setPairError(j?.why ? String(j.why) : "The device rejected pairing."); }
      else if (res.status === 400) {
        const j = await res.json().catch(() => ({}));
        if (j.error === "label_pin_required") setPairError("This board needs the PIN from its label.");
        else if (j.error === "invalid_label_pin") setPairError("The label PIN is 4 to 12 digits.");
        else setPairError(j?.error ? String(j.error) : `Confirm failed (${res.status})`);
      } else { const j = await res.json().catch(() => ({})); setPairError(j?.error ? String(j.error) : `Confirm failed (${res.status})`); }
    } catch (e) { setPairError(e instanceof Error ? e.message : "Network error"); }
    setPairConfirming(false);
  }, [pairSession, labelPin, showToast, fetchWorkers, onPaired]);

  const handleBlePairCancel = useCallback(() => {
    if (pairSession) cancelBlePairSession(pairSession.session);
    setPairSession(null); setLabelPin(""); setPinRequired(false); setPairError(null);
  }, [pairSession, cancelBlePairSession]);

  return {
    bleDevices, bleScanning, bleScanned, bleScanError, handleBleScan,
    pairSession, pairStarting, pairConfirming, pairError, pairCodeRef,
    labelPin, setLabelPin, pinRequired,
    handleBlePairStart, handleBlePairConfirm, handleBlePairCancel,
  };
}

export function BluetoothPairingPanel({ pairing }: { pairing: ReturnType<typeof useBluetoothPairing> }) {
  const {
    bleDevices, bleScanning, bleScanned, bleScanError, handleBleScan,
    pairSession, pairStarting, pairConfirming, pairError, pairCodeRef,
    labelPin, setLabelPin, pinRequired,
    handleBlePairStart, handleBlePairConfirm, handleBlePairCancel,
  } = pairing;

  if (pairSession) {
    return (
      <div>
        <p className="text-[11px] text-shell-text-tertiary mb-2">
          Pairing with {pairSession.name}. If the device has a screen, check it shows the same code.
        </p>
        <div ref={pairCodeRef} tabIndex={-1} aria-label={`Pairing code ${pairSession.code.split("").join(" ")}`} className="py-3 text-center outline-none">
          <span aria-hidden="true" className="text-3xl font-mono font-bold tracking-[0.2em] text-shell-text">
            {pairSession.code.slice(0, 3)} {pairSession.code.slice(3)}
          </span>
        </div>
        <div className="mb-3">
          <label className="block text-[10px] text-shell-text-tertiary mb-1" htmlFor="label-pin">Label PIN</label>
          <input id="label-pin" data-testid="label-pin-input" type="text" inputMode="numeric" autoComplete="off" value={labelPin}
            onChange={(e) => setLabelPin(e.target.value)} aria-describedby="label-pin-help" aria-required={pinRequired}
            aria-label="Label PIN" role="textbox"
            className="w-full h-9 mb-1 rounded-md border border-white/10 bg-shell-bg px-2.5 text-sm text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20" />
          <p id="label-pin-help" className="text-[10px] text-shell-text-tertiary">The PIN printed on the board's label. Leave empty if your board has no label.</p>
        </div>
        {pairError && <p className="text-[11px] text-red-300 mt-1" role="alert">{pairError}</p>}
        <div className="flex justify-end gap-2 mt-3">
          <Button variant="ghost" size="sm" onClick={handleBlePairCancel} disabled={pairConfirming}>Cancel</Button>
          <Button variant="default" size="sm" onClick={handleBlePairConfirm}
            disabled={pairConfirming || (pinRequired && (labelPin.trim().length < 4 || labelPin.trim().length > 12))}>
            {pairConfirming ? "Pairing..." : "Pair"}
          </Button>
        </div>
      </div>
    );
  }

  if (bleScanError === "unavailable") {
    return (
      <div className="py-6 text-center">
        <Bluetooth size={20} className="mx-auto mb-2 text-shell-text-tertiary" />
        <p className="text-[11px] text-shell-text-tertiary">Bluetooth isn't available on this controller.</p>
      </div>
    );
  }

  return (
    <div>
      <div aria-live="polite" className="min-h-[2rem]">
        {bleScanned && !bleScanning && bleDevices.length === 0 ? (
          <div className="py-4 text-center">
            <p className="text-[11px] text-shell-text-tertiary mb-3">
              No taOS devices found. Power the device on; it stays pairable until it's paired.
            </p>
          </div>
        ) : bleDevices.length > 0 ? (
          <div className="space-y-1.5 mb-3 max-h-56 overflow-y-auto" aria-label="Nearby Bluetooth devices">
            {bleDevices.map((d) => {
              const paired = d.paired === true || d.state === "paired";
              const disabled = paired || !d.pairable;
              const label = paired ? "Already paired" : "Not pairable";
              return (
                <div key={d.address} className="flex items-center justify-between gap-2 p-2 rounded-md border border-white/5 bg-white/[0.02]">
                  <div className="flex items-center gap-2 min-w-0">
                    <BleSignalIcon rssi={d.rssi} />
                    <span className="text-[12px] text-shell-text truncate">{d.name}</span>
                  </div>
                  <Button size="sm" variant="outline" disabled={disabled || pairStarting} onClick={() => handleBlePairStart(d)}
                    aria-label={disabled ? `${d.name}: ${label.toLowerCase()}` : `Pair with ${d.name}`}>
                    {disabled ? label : pairStarting ? "Starting..." : "Pair"}
                  </Button>
                </div>
              );
            })}
          </div>
        ) : !bleScanning ? (
          <p className="text-[11px] text-shell-text-tertiary mb-3">Search for nearby taOS devices over Bluetooth.</p>
        ) : null}
      </div>
      {bleScanError === "error" && <p className="text-[11px] text-red-300 mb-2" role="alert">Scan failed. Try again.</p>}
      {pairError && <p className="text-[11px] text-red-300 mb-2" role="alert">{pairError}</p>}
      <Button variant="secondary" size="sm" onClick={handleBleScan} disabled={bleScanning} className="gap-1.5 w-full justify-center"
        aria-label={bleScanned ? "Search again" : "Search"}>
        {bleScanning ? <Loader2 size={14} className="animate-spin" /> : <Bluetooth size={14} />}
        {bleScanning ? "Searching nearby…" : bleScanned ? "Search again" : "Search"}
      </Button>
    </div>
  );
}
