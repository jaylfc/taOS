import { useCallback, useState, useEffect, useRef, type FormEvent } from "react";
import { AlertTriangle } from "lucide-react";
import { PillButton } from "@/components/look";
import { withCsrf } from "@/lib/csrf";
import { ChoiceRow } from "./ChoiceRow";
import { Field, Group, Input, Loading, Problem, Spot } from "./parts";

type Method = "swipe" | "pin" | "password";

interface LockState {
  unlock_method: Method;
  has_pin: boolean;
  swipe_available: boolean;
}

const PIN_MIN = 4;
const PIN_MAX = 12;

const OPTIONS: { id: Method | "pattern"; label: string; desc: string }[] = [
  { id: "swipe", label: "Swipe", desc: "Swipe up on the lock screen to open taOS. No code." },
  { id: "pin", label: "PIN", desc: `${PIN_MIN}-${PIN_MAX} digits on the lock screen keypad.` },
  { id: "password", label: "Password", desc: "Your account password." },
  { id: "pattern", label: "Pattern", desc: "Coming soon" },
];

export const SWIPE_WARNING = "Anyone holding this device can open taOS.";

/** Settings -> Lock screen: how this device's own screen unlocks.
 *
 *  Changing the method always costs the CURRENT account password: the server
 *  refuses without it, and Swipe in particular turns a moment at an unlocked
 *  screen into a permanent way in. Choosing PIN with no PIN set collects one
 *  first (POST /auth/pin, which needs the same password). */
export function LockScreenPanel() {
  const [state, setState] = useState<LockState | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [choice, setChoice] = useState<Method | null>(null);
  const [password, setPassword] = useState("");
  const [pin, setPin] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const load = useCallback(async () => {
    setLoadError(null);
    try {
      const res = await fetch("/api/settings/lock", { credentials: "include" });
      const body = await res.json().catch(() => null);
      if (!mounted.current) return;
      if (!res.ok || !body?.unlock_method) {
        setLoadError("Could not load the lock screen setting.");
        return;
      }
      setState(body);
      setChoice(body.unlock_method);
    } catch {
      if (mounted.current) setLoadError("Could not reach taOS.");
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const changing = state !== null && choice !== null && choice !== state.unlock_method;
  const needsPin = changing && choice === "pin" && !state?.has_pin;

  const reset = () => { setPassword(""); setPin(""); setConfirm(""); setError(null); };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (busy || !state || !choice) return;
    if (needsPin) {
      if (!/^\d+$/.test(pin) || pin.length < PIN_MIN || pin.length > PIN_MAX) {
        setError(`A PIN must be ${PIN_MIN}-${PIN_MAX} digits.`);
        return;
      }
      if (pin !== confirm) { setError("The two PINs do not match."); return; }
    }
    if (!password) { setError("Enter your current password to confirm."); return; }
    setBusy(true);
    setError(null);
    try {
      let hasPin = state.has_pin;
      if (needsPin) {
        const r = await fetch("/auth/pin", withCsrf({
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pin, password }),
        }));
        const b = await r.json().catch(() => null);
        if (!mounted.current) return;
        if (!r.ok || !b?.ok) { setError(b?.error || "Could not save the PIN."); return; }
        hasPin = true;
      }
      const res = await fetch("/api/settings/lock", withCsrf({
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ unlock_method: choice, current_password: password }),
      }));
      const body = await res.json().catch(() => null);
      if (!mounted.current) return;
      if (!res.ok || !body?.ok) {
        // Keep the PIN we may have just set reflected, even if the switch failed.
        if (hasPin !== state.has_pin) setState({ ...state, has_pin: hasPin });
        setError(body?.error || "Could not change the lock screen.");
        return;
      }
      setState({
        unlock_method: body.unlock_method,
        has_pin: body.has_pin,
        swipe_available: body.swipe_available,
      });
      setChoice(body.unlock_method);
      reset();
      setStatus("Lock screen updated.");
    } catch {
      if (mounted.current) setError("Could not reach taOS. Check the connection and try again.");
    } finally {
      if (mounted.current) setBusy(false);
    }
  };

  return (
    <section aria-label="Lock screen settings">
      {loadError && <Problem onRetry={() => void load()}>{loadError}</Problem>}
      {!state && !loadError && <Loading />}

      {state && (
        <form onSubmit={save}>
          <fieldset className="m-0 min-w-0 border-0 p-0">
            <legend className="sr-only">Unlock method</legend>
            <Spot id="lock.method">
              <Group title="Unlock method" lead="For this device's own screen. Over the network your password is always needed.">
                {OPTIONS.map((opt) => {
                  const noSwipe = opt.id === "swipe" && !state.swipe_available;
                  return (
                    <ChoiceRow key={opt.id} id={`unlock-${opt.id}`} name="unlock-method" value={opt.id} label={opt.label}
                      hint={noSwipe ? "Only available when this device has a single account." : opt.desc}
                      checked={choice === opt.id} disabled={busy || noSwipe || opt.id === "pattern"}
                      onPick={() => { setChoice(opt.id as Method); setStatus(""); reset(); }} />
                  );
                })}
              </Group>
            </Spot>
          </fieldset>

          {changing && (
            <Group title={`Change to ${OPTIONS.find((o) => o.id === choice)!.label}`}>
              <div className="flex min-w-0 flex-1 flex-col gap-3 py-1.5">
                {choice === "swipe" && (
                  <p role="note" className="m-0 flex items-center gap-2 text-[13px] text-warning-text">
                    <AlertTriangle size={16} aria-hidden="true" className="shrink-0" /> {SWIPE_WARNING}
                  </p>
                )}
                {needsPin && (
                  <>
                    <Field id="lock-pin-new" label="New PIN">
                      <Input id="lock-pin-new" type="password" inputMode="numeric" autoComplete="off" maxLength={PIN_MAX} value={pin}
                        onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
                    </Field>
                    <Field id="lock-pin-confirm" label="Confirm PIN">
                      <Input id="lock-pin-confirm" type="password" inputMode="numeric" autoComplete="off" maxLength={PIN_MAX} value={confirm}
                        onChange={(e) => setConfirm(e.target.value.replace(/\D/g, ""))} />
                    </Field>
                  </>
                )}
                <Field id="lock-current-password" label="Current password">
                  <Input id="lock-current-password" type="password" autoComplete="current-password" value={password}
                    onChange={(e) => setPassword(e.target.value)} />
                </Field>
                {error && <p role="alert" className="m-0 text-[13px] text-warning-text">{error}</p>}
                <div className="flex justify-end gap-2">
                  <PillButton disabled={busy} onClick={() => { setChoice(state.unlock_method); reset(); }}>Cancel</PillButton>
                  <PillButton type="submit" variant="primary" disabled={busy}>{busy ? "Saving..." : "Save"}</PillButton>
                </div>
              </div>
            </Group>
          )}
          <p aria-live="polite" className="m-0 text-[13px] text-shell-ok">{status}</p>
        </form>
      )}
    </section>
  );
}
