import { useState, useEffect, useRef, type FormEvent } from "react";
import { PillButton } from "@/components/look";
import { withCsrf } from "@/lib/csrf";
import { Field, Group, Input, Row } from "./parts";

/* ------------------------------------------------------------------ */
/*  Sign-in method (PIN)                                              */
/* ------------------------------------------------------------------ */

const PIN_MIN = 4;
const PIN_MAX = 12;

/** Set, change or turn off the PIN used to sign in on this device's own
 *  screen.
 *
 *  A PIN exists for the touchscreen case: a wall panel or pi-top has no
 *  keyboard, so a typed password locks the owner out of their own machine.
 *  It is deliberately NOT a general credential — the server refuses PIN
 *  sign-in from anywhere but the console — so this card says where it works
 *  rather than leaving the user to discover it does nothing over the network.
 *
 *  Setting one costs the account password even though the caller already holds
 *  a session: a PIN is a lasting way back into the device, so minting one must
 *  cost the real credential. Turning it off costs nothing, because removing a
 *  credential only ever reduces what an attacker can reach — and demanding a
 *  typed password to disable it would be unperformable on the very device this
 *  feature serves. */
export function SignInMethodCard({ initial }: { initial: boolean }) {
  const [hasPin, setHasPin] = useState(initial);
  const [open, setOpen] = useState(false);
  const [pin, setPin] = useState("");
  const [confirm, setConfirm] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string>("");
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const reset = () => { setPin(""); setConfirm(""); setPassword(""); setError(null); };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    // Checked here as well as on the server so the user is told which field is
    // wrong instead of being handed one generic refusal.
    if (!/^\d+$/.test(pin) || pin.length < PIN_MIN || pin.length > PIN_MAX) {
      setError(`A PIN must be ${PIN_MIN}-${PIN_MAX} digits.`);
      return;
    }
    if (pin !== confirm) { setError("The two PINs do not match."); return; }
    if (!password) { setError("Enter your account password to confirm."); return; }
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/auth/pin", withCsrf({
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin, password }),
      }));
      const body = await res.json().catch(() => null);
      if (!mounted.current) return;
      if (!res.ok || !body?.ok) {
        setError(body?.error || "Could not save the PIN.");
        return;
      }
      setHasPin(true);
      setOpen(false);
      reset();
      setStatus("PIN saved. You can now sign in with it on this screen.");
    } catch {
      if (mounted.current) setError("Could not reach taOS. Check the connection and try again.");
    } finally {
      if (mounted.current) setBusy(false);
    }
  };

  const disable = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/auth/pin", withCsrf({ method: "DELETE", credentials: "include" }));
      const body = await res.json().catch(() => null);
      if (!mounted.current) return;
      if (!res.ok || !body?.ok) {
        setError(body?.error || "Could not turn off the PIN.");
        return;
      }
      setHasPin(false);
      setOpen(false);
      reset();
      setStatus("PIN turned off. Sign in with your password.");
    } catch {
      if (mounted.current) setError("Could not reach taOS. Check the connection and try again.");
    } finally {
      if (mounted.current) setBusy(false);
    }
  };

  return (
    <Group label="PIN sign-in">
      <Row
        title="PIN sign-in"
        setting="account.pin"
        hint={(
          <>
            {PIN_MIN}-{PIN_MAX} digits for this device's own screen, when there is no keyboard. It works only on that screen; over the network your password is still needed.
            {/* Announced to screen readers without stealing focus. */}
            <span aria-live="polite" className={status && !open ? "mt-1 block text-shell-ok" : "sr-only"}>{status}</span>
            {/* Turning it off can only fail while the form is closed, so its
                error is told here too: the PIN is then still on. */}
            {error && !open && <span role="alert" className="mt-1 block text-warning-text">{error}</span>}
          </>
        )}
      >
        <span className={`text-[13px] font-semibold ${hasPin ? "text-shell-ok" : "text-shell-text/70"}`}>{hasPin ? "On" : "Off"}</span>
        {!open && hasPin && <PillButton onClick={() => void disable()} disabled={busy}>{busy ? "Turning off..." : "Turn off"}</PillButton>}
        {!open && <PillButton onClick={() => { setStatus(""); reset(); setOpen(true); }}>{hasPin ? "Change PIN" : "Set up a PIN"}</PillButton>}
      </Row>
      {open && (
        <form onSubmit={save} className="flex min-w-0 flex-1 flex-col gap-3 py-1.5">
          <Field id="pin-new" label="New PIN">
            <Input id="pin-new" type="password" inputMode="numeric" autoComplete="off" autoFocus maxLength={PIN_MAX} value={pin}
              onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
          </Field>
          <Field id="pin-confirm" label="Confirm PIN">
            <Input id="pin-confirm" type="password" inputMode="numeric" autoComplete="off" maxLength={PIN_MAX} value={confirm}
              onChange={(e) => setConfirm(e.target.value.replace(/\D/g, ""))} />
          </Field>
          <Field id="pin-password" label="Account password" hint="Confirms it is you setting a new way into this device.">
            <Input id="pin-password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          {error && <p role="alert" className="m-0 text-[13px] text-warning-text">{error}</p>}
          <div className="flex justify-end gap-2">
            <PillButton onClick={() => { setOpen(false); reset(); }} disabled={busy}>Cancel</PillButton>
            <PillButton type="submit" variant="primary" disabled={busy}>{busy ? "Saving..." : "Save PIN"}</PillButton>
          </div>
        </form>
      )}
    </Group>
  );
}
