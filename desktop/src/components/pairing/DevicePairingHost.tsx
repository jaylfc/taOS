import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { decidePairing, fetchActivePairing, type PairRequest } from "@/lib/device-pairing";
import { useDevicePairingStore } from "@/stores/device-pairing-store";
import { DevicePairingDialog, type PairOutcome } from "./DevicePairingDialog";

/** While a dialog is open: notices a timeout and too many wrong codes, which
 *  send no event. */
const POLL_MS = 3000;
/** A closed dialog silences that device for a minute; ask again just after. */
const AFTER_CLOSE_MS = 61_000;

/** Opens the pairing dialog by itself when a device asks to pair, on every
 *  signed-in desktop of the owner. One request at a time. */
export function DevicePairingHost() {
  const epoch = useDevicePairingStore((s) => s.epoch);
  const [request, setRequest] = useState<PairRequest | null>(null);
  const [outcome, setOutcome] = useState<PairOutcome | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // What the dialog holds now, readable by a fetch that finishes later.
  const shown = useRef({ id: null as string | null, address: "", frozen: false, ended: false });
  const later = useRef<ReturnType<typeof setTimeout>>(undefined);
  const latest = useRef(0);

  const load = useCallback(async () => {
    const turn = ++latest.current;
    const next = await fetchActivePairing();
    const now = shown.current;
    // An older answer, an unknown one, or an answer being given or shown.
    if (turn !== latest.current || next === undefined || (now.frozen && !now.ended)) return;
    // The device started again: show its new code, not "ended".
    const again = !!next && next.id !== now.id && next.address === now.address;
    if (now.id && next?.id !== now.id && !again) {
      if (!now.ended) {
        now.frozen = now.ended = true;
        setOutcome("ended");
      }
      return;
    }
    if (again) {
      now.frozen = now.ended = false;
      setOutcome(null);
      setError(null);
    }
    now.id = next?.id ?? null;
    now.address = next?.address ?? "";
    setRequest(next);
  }, []);

  useEffect(() => {
    void load();
  }, [load, epoch]);

  useEffect(() => () => clearTimeout(later.current), []);

  const open = request !== null && outcome === null;
  useEffect(() => {
    if (!open) return;
    const timer = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(timer);
  }, [open, load]);

  const decide = useCallback(async (approve: boolean, closed = false) => {
    if (!shown.current.id || shown.current.frozen) return;
    shown.current.frozen = true;
    setBusy(true);
    setError(null);
    const failed = await decidePairing(shown.current.id, approve, closed);
    setBusy(false);
    if (failed) {
      shown.current.frozen = false;
      setError(failed);
      void load();
      return;
    }
    setOutcome(approve ? "added" : closed ? "closed" : "refused");
    if (closed) later.current = setTimeout(() => void load(), AFTER_CLOSE_MS);
  }, [load]);

  const done = useCallback(() => {
    shown.current = { id: null, address: "", frozen: false, ended: false };
    setRequest(null);
    setOutcome(null);
    setError(null);
    void load();
  }, [load]);

  if (!request) return null;
  return createPortal(
    <DevicePairingDialog
      request={request}
      outcome={outcome}
      busy={busy}
      error={error}
      onApprove={() => void decide(true)}
      onDeny={() => void decide(false)}
      onClose={() => void decide(false, true)}
      onDone={done}
    />,
    document.body,
  );
}
