/** The PIN a person types on a paired device to allow something risky. */
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui";

const URL = "/api/order-pin";

interface PinState {
  set: boolean;
  off: boolean;
  wait_s?: number;
}

export function DevicePin() {
  const [state, setState] = useState<PinState | null>(null);
  const [typing, setTyping] = useState(false);
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const call = useCallback(async (path: string, init?: RequestInit) => {
    const res = await fetch(URL + path, init);
    const body = await res.json().catch(() => null);
    if (!res.ok) throw new Error(typeof body?.error === "string" ? body.error : "");
    return body as PinState;
  }, []);

  useEffect(() => {
    let current = true;
    call("").then(
      (s) => current && setState(s),
      () => {}, // an older taOS has no PIN: show nothing
    );
    return () => {
      current = false;
    };
  }, [call]);

  async function change(path: string, init: RequestInit) {
    setBusy(true);
    setError(null);
    try {
      setState(await call(path, init));
      setTyping(false);
    } catch (e) {
      setError((e instanceof Error && e.message) || "Could not save the change.");
    } finally {
      setPin("");
      setBusy(false);
    }
  }

  if (state === null) return null;
  const minutes = Math.ceil((state.wait_s ?? 0) / 60);
  return (
    <section aria-label="Device PIN" className="pt-3 space-y-1">
      <h3 className="text-xs font-semibold text-shell-text">Device PIN</h3>
      <p className="text-xs text-shell-text-secondary">
        {state.off
          ? "Switched off after too many wrong tries. If that was not you, remove devices you do not know first."
          : minutes > 0
            ? `Typed wrong too often. Devices can try again in ${minutes === 1 ? "1 minute" : `${minutes} minutes`}.`
            : "Your devices ask for it before something risky. It is not your sign-in PIN."}
      </p>
      {error && (
        <p role="alert" className="text-xs text-red-300">
          {error}
        </p>
      )}
      {typing ? (
        <form
          className="flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void change("", {
              method: "PUT",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ pin }),
            });
          }}
        >
          <input
            aria-label="New PIN, four digits"
            type="password"
            inputMode="numeric"
            autoComplete="one-time-code"
            autoFocus
            maxLength={4}
            value={pin}
            onChange={(e) => setPin(e.target.value.replace(/[^0-9]/g, ""))}
            className="h-9 w-24 rounded-md bg-shell-surface px-2 text-sm text-shell-text"
          />
          <Button type="submit" size="sm" disabled={busy || pin.length !== 4}>
            Save
          </Button>
          <Button type="button" variant="secondary" size="sm" onClick={() => { setTyping(false); setPin(""); setError(null); }}>
            Cancel
          </Button>
        </form>
      ) : (
        <div className="flex items-center gap-2">
          {state.off && (
            <Button size="sm" disabled={busy} onClick={() => change("/unlock", { method: "POST" })}>
              Switch on again
            </Button>
          )}
          <Button variant="secondary" size="sm" disabled={busy} onClick={() => setTyping(true)}>
            {state.set ? "Change PIN" : "Set a PIN"}
          </Button>
          {state.set && (
            <Button variant="secondary" size="sm" disabled={busy} onClick={() => change("", { method: "DELETE" })}>
              Remove PIN
            </Button>
          )}
        </div>
      )}
    </section>
  );
}
