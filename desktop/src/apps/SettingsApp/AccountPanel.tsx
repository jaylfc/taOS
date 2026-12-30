import { useState, useEffect, useCallback, useRef } from "react";
import { useLatest, usePending } from "@/hooks/use-overlap";
import { fetchAccount, logout, type Account, type AccountState } from "@/lib/account-client";
import { LocalAccountCard, CountryCard, type LocalUser } from "./LocalAccountCards";
import { Loading, Problem, Spot } from "./parts";
import { SignInMethodCard } from "./SignInMethodCard";
import { SignedIn, SignedOut } from "./TaosAccountViews";
import { isObject, useRead } from "./use-read";
import { SignedInDevices } from "./SignedInDevices";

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

  const take = useLatest();
  const signingOut = usePending();
  // false: something newer has been answered meanwhile, so this one is not shown
  const load = useCallback(async () => {
    const newest = take();
    const next = await fetchAccount();
    if (!mounted.current || !newest(next.kind !== "unavailable")) return null;
    setState(next);
    return next;
  }, [take]);
  useEffect(() => { void load(); }, [load]);
  const signedIn = (account: Account) => {
    take()();
    setState({ kind: "signed-in", account });
  };

  const handleSignOut = () => signingOut.run("out", async () => {
    setStillIn(false);
    await logout();
    // what was asked before this says who was signed in then
    take()();
    // what is really true now: the service may not have done it
    const now = await load();
    if (mounted.current && now) setStillIn(now.kind === "signed-in");
  });

  return (
    <section aria-label="Account">
      <ThisDevice />
      <Spot id="account.devices">
        <SignedInDevices />
      </Spot>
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
        {state.kind === "signed-out" && <SignedOut onSignedIn={signedIn} />}
        {stillIn && <Problem>That did not work: this device is still connected.</Problem>}
        {state.kind === "signed-in" && <SignedIn account={state.account} busy={signingOut.has("out")} onSignOut={() => void handleSignOut()} />}
      </Spot>
    </section>
  );
}
