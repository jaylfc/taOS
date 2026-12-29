import { useState, useEffect, useCallback, useRef } from "react";
import { AlertCircle } from "lucide-react";
import { Button, Card } from "@/components/ui";
import { fetchAccount, logout, type AccountState } from "@/lib/account-client";
import { LocalAccountCard, CountryCard } from "./LocalAccountCards";
import { SignInMethodCard } from "./SignInMethodCard";
import { SignedIn, SignedOut } from "./TaosAccountViews";

/* ------------------------------------------------------------------ */
/*  Account section                                                   */
/* ------------------------------------------------------------------ */

export function AccountSection() {
  const [state, setState] = useState<AccountState>({ kind: "loading" });
  const mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);

  const load = useCallback(async () => {
    const next = await fetchAccount();
    if (mounted.current) setState(next);
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleSignOut = async () => {
    await logout();
    if (mounted.current) setState({ kind: "signed-out" });
  };

  return (
    <section aria-label="Account">
      <h2 className="text-lg font-semibold mb-2">Account</h2>

      {/* This device */}
      <h3 className="text-sm font-semibold text-shell-text-secondary uppercase tracking-wider mb-3">This device</h3>
      <LocalAccountCard />
      <SignInMethodCard />
      <CountryCard />

      {/* taOS account */}
      <h3 className="text-sm font-semibold text-shell-text-secondary uppercase tracking-wider mb-3">taOS account</h3>
      <p className="text-xs text-shell-text-tertiary mb-5">
        Your taOS account is your identity across your taOS devices. taOSgo adds secure access from outside your home network.
      </p>

      {state.kind === "loading" && (
        <p className="text-sm text-shell-text-tertiary">Loading...</p>
      )}

      {state.kind === "unavailable" && (
        <Card className="p-4">
          <p className="text-sm flex items-center gap-2">
            <AlertCircle size={14} className="text-amber-400" />
            The account service is not reachable right now.
          </p>
          <p className="text-xs text-shell-text-tertiary mt-1">
            Accounts run on taos.my; try again once you are connected.
          </p>
          <Button variant="outline" size="sm" onClick={load} className="mt-3">Retry</Button>
        </Card>
      )}

      {state.kind === "signed-out" && (
        <>
          <p className="text-sm font-medium mb-3">Not connected</p>
          <SignedOut onSignedIn={(account) => setState({ kind: "signed-in", account })} />
        </>
      )}

      {state.kind === "signed-in" && (
        <SignedIn account={state.account} onSignOut={handleSignOut} />
      )}
    </section>
  );
}
