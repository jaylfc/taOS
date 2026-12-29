import { useState, useEffect, useCallback, useRef } from "react";
import { fetchAccount, logout, type AccountState } from "@/lib/account-client";
import { LocalAccountCard, CountryCard, type LocalUser } from "./LocalAccountCards";
import { Loading, Problem, Spot } from "./parts";
import { SignInMethodCard } from "./SignInMethodCard";
import { SignedIn, SignedOut } from "./TaosAccountViews";
import { isObject, useRead } from "./use-read";

/** Who is signed in here, read once for the three cards about it. */
function ThisDevice() {
  const { data, failed, busy, reload } = useRead("/auth/status", (b) =>
    isObject(b) ? { user: b.authenticated && isObject(b.user) ? (b.user as LocalUser) : null } : null);
  return (
    <>
      {failed && <Problem role="status" onRetry={reload}>Could not read who is signed in on this device.</Problem>}
      {!data && busy && <Loading />}
      {data && !data.user && <p className="m-0 mb-5 text-sm text-shell-text/70">Nobody is signed in on this device.</p>}
      {data?.user && (
        <>
          <LocalAccountCard user={data.user} />
          <SignInMethodCard initial={!!data.user.has_pin} />
          <CountryCard user={data.user} />
        </>
      )}
    </>
  );
}

export function AccountSection() {
  const [state, setState] = useState<AccountState>({ kind: "loading" });
  const [stillIn, setStillIn] = useState(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const load = useCallback(async () => {
    const next = await fetchAccount();
    if (mounted.current) setState(next);
    return next;
  }, []);
  useEffect(() => { void load(); }, [load]);

  const handleSignOut = async () => {
    setStillIn(false);
    await logout();
    // what is really true now: the service may not have done it
    const now = await load();
    if (mounted.current) setStillIn(now.kind === "signed-in");
  };

  return (
    <section aria-label="Account">
      <ThisDevice />
      <Spot id="account.taos">
        <h3 className="m-0 mb-1 text-[15px] font-semibold">taOS account</h3>
        <p className="m-0 mb-3 text-[13px] text-shell-text/70">
          {state.kind === "signed-out" && <><span className="font-semibold">Not connected</span>{". "}</>}
          <span>Connecting lets your devices share one account.</span>
        </p>
        {state.kind === "loading" && <Loading />}
        {state.kind === "unavailable" && (
          <Problem role="status" onRetry={() => void load()}>
            The account service is not reachable right now. Accounts run on taos.my; try again once you are connected.
          </Problem>
        )}
        {state.kind === "signed-out" && <SignedOut onSignedIn={(account) => setState({ kind: "signed-in", account })} />}
        {stillIn && <Problem>That did not work: this device is still connected.</Problem>}
        {state.kind === "signed-in" && <SignedIn account={state.account} onSignOut={() => void handleSignOut()} />}
      </Spot>
    </section>
  );
}
