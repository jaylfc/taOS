import { useNotificationStore } from "@/stores/notification-store";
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
/** The longest delay a browser timer takes. */
const MAX_TIMER_MS = 2 ** 31 - 1;

const NOTHING = { id: null as string | null, ref: "", address: "", expires: Infinity, frozen: false, ended: false };

/** Opens the pairing dialog by itself when a device asks to pair, on every
 *  signed-in desktop of the owner. One request at a time. */
export function DevicePairingHost() {
  const epoch = useDevicePairingStore((s) => s.epoch);
  const [request, setRequest] = useState<PairRequest | null>(null);
  const [outcome, setOutcome] = useState<PairOutcome | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [rights, setRights] = useState<string[]>([]);
  const hold = useDevicePairingStore((s) => s.hold);
  const ended = useDevicePairingStore((s) => s.ended);
  // What the dialog holds now, readable by a fetch that finishes later.
  const shown = useRef({ ...NOTHING });
  const later = useRef<ReturnType<typeof setTimeout>>(undefined);
  // Locked requests the person has read about: the controller keeps them open.
  const seen = useRef(new Set<string>());
  const latest = useRef(0);

  /** Time ran out: no event says so, each page sees it for itself. */
  const runOut = useCallback(() => {
    if (shown.current.frozen) return;
    shown.current.frozen = shown.current.ended = true;
    setOutcome("ended");
    const { ref } = shown.current;
    if (ref) useNotificationStore.getState().dropPairing(ref);
    void fetchActivePairing(); // has the controller retire its notification
  }, []);

  const load = useCallback(async () => {
    const turn = ++latest.current;
    let next = await fetchActivePairing();
    if (next?.state === "locked" && seen.current.has(next.id)) next = null;
    const now = shown.current;
    // An older answer, an unknown one, or an answer being given or shown.
    if (turn !== latest.current || next === undefined || (now.frozen && !now.ended)) return;
    const changed = next?.id !== now.id;
    // The "ran out" page stays until Done, unless the same device started again.
    if (now.ended && !(changed && next && next.address === now.address)) return;
    if (changed) {
      if (now.id && !now.ended && next?.address !== now.address && Date.now() >= now.expires) {
        runOut();
        return;
      }
      // Answered somewhere else, or replaced: no result page here.
      setOutcome(null);
      setError(null);
      setRights([]);
    }
    shown.current = next
      ? { ...NOTHING, id: next.id, ref: next.ref, address: next.address, expires: Date.parse(next.expires_at) }
      : { ...NOTHING };
    setRequest(next);
  }, [runOut]);

  useEffect(() => {
    void load();
  }, [load, epoch]);

  useEffect(() => () => clearTimeout(later.current), []);

  const open = request !== null && outcome === null;
  const expiresAt = request?.expires_at;
  useEffect(() => {
    if (!open || !expiresAt) return;
    const left = Math.max(0, Date.parse(expiresAt) - Date.now());
    const timer = setTimeout(runOut, Math.min(left, MAX_TIMER_MS));
    return () => clearTimeout(timer);
  }, [open, expiresAt, runOut]);

  // A tab that slept, or a phone that was locked, may have missed the events.
  useEffect(() => {
    const back = () => {
      if (document.visibilityState === "visible") void load();
    };
    document.addEventListener("visibilitychange", back);
    return () => document.removeEventListener("visibilitychange", back);
  }, [load]);

  const heldRef = request?.ref ?? null;
  useEffect(() => hold(heldRef), [heldRef, hold]);
  useEffect(() => {
    if (heldRef && outcome) ended(heldRef);
  }, [heldRef, outcome, ended]);

  useEffect(() => {
    if (!open) return;
    const timer = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(timer);
  }, [open, load]);

  const decide = useCallback(async (approve: boolean, closed = false) => {
    const { id } = shown.current;
    if (!id || shown.current.frozen) return;
    shown.current.frozen = true;
    setBusy(true);
    setError(null);
    const failed = await decidePairing(id, approve, closed, approve ? rights : []);
    setBusy(false);
    if (failed) {
      // Answered somewhere else a moment earlier: nothing to tell.
      const next = await fetchActivePairing();
      if (next !== undefined && next?.id !== id) {
        shown.current = { ...NOTHING };
        setRequest(null);
        void load();
        return;
      }
      shown.current.frozen = false;
      setError(failed);
      void load();
      return;
    }
    setOutcome(approve ? "added" : closed ? "closed" : "refused");
    if (closed) later.current = setTimeout(() => void load(), AFTER_CLOSE_MS);
  }, [load, rights]);

  const done = useCallback(() => {
    if (shown.current.id) seen.current.add(shown.current.id);
    shown.current = { ...NOTHING };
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
      rights={rights}
      onRights={setRights}
      onApprove={() => void decide(true)}
      onDeny={() => void decide(false)}
      onClose={() => void decide(false, true)}
      onDone={done}
    />,
    document.body,
  );
}
