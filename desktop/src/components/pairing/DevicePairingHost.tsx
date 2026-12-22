import { useNotificationStore } from "@/stores/notification-store";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { decidePairing, fetchActivePairing, type PairRequest } from "@/lib/device-pairing";
import { useDevicePairingStore } from "@/stores/device-pairing-store";
import { DevicePairingDialog, type PairOutcome } from "./DevicePairingDialog";

/** While a dialog is open: notices a timeout and too many wrong codes, which
 *  send no event. Counted from the end of the last answer. */
const POLL_MS = 3000;
/** With none open. A request made while its device is silenced, after a closed
 *  dialog, never sends an event: every page has to ask. */
const IDLE_POLL_MS = 30_000;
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
  // One question to the controller at a time; asked again if anything happened meanwhile.
  const running = useRef<Promise<void>>(undefined);
  const again = useRef(false);
  // Locked requests the person has read about: the controller keeps them open.
  const seen = useRef(new Set<string>());
  const latest = useRef(0);
  // The question on its way, so that news can replace it.
  const asking = useRef<AbortController>(undefined);

  /** Time ran out: no event says so, each page sees it for itself. */
  const runOut = useCallback(() => {
    if (shown.current.frozen) return;
    shown.current.frozen = shown.current.ended = true;
    setOutcome("ended");
    const { ref } = shown.current;
    if (ref) useNotificationStore.getState().dropPairing(ref);
    void fetchActivePairing(); // has the controller retire its notification
  }, []);

  const ask = useCallback(async () => {
    const turn = latest.current;
    asking.current = new AbortController();
    let next = await fetchActivePairing(asking.current.signal);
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

  const load = useCallback(() => {
    again.current = true;
    running.current ??= (async () => {
      try {
        while (again.current) {
          again.current = false;
          await ask();
        }
      } finally {
        running.current = undefined;
      }
    })();
    return running.current;
  }, [ask]);

  useEffect(() => {
    asking.current?.abort(); // it may be hanging, and is older than this news
    void load();
  }, [load, epoch]);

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
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const wait = () => {
      timer = setTimeout(async () => {
        if (document.visibilityState !== "hidden") await load();
        if (alive) wait();
      }, open ? POLL_MS : IDLE_POLL_MS);
    };
    wait();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [open, load]);

  // `id` is the request on screen: a newer one may be held but not drawn yet.
  const decide = useCallback(async (id: string, approve: boolean, closed = false) => {
    if (shown.current.id !== id || shown.current.frozen) return;
    shown.current.frozen = true;
    latest.current++; // an answer still on its way is out of date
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
  }, [load, rights]);

  const done = useCallback(() => {
    if (shown.current.id) seen.current.add(shown.current.id);
    shown.current = { ...NOTHING };
    latest.current++;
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
      onApprove={() => void decide(request.id, true)}
      onDeny={() => void decide(request.id, false)}
      onClose={() => void decide(request.id, false, true)}
      onDone={done}
    />,
    document.body,
  );
}
