import { useState, useEffect, useRef, type FormEvent } from "react";
import { AtSign, LogOut, Plane, UserCircle } from "lucide-react";
import { PillButton, PillTabs } from "@/components/look";
import { login, register, isAuthError, type Account, type TaosgoStatus } from "@/lib/account-client";
import { Field, Group, Input, Row } from "./parts";

const TAOSGO_STATUS: Record<TaosgoStatus, { label: string; tone: string }> = {
  none: { label: "Not subscribed", tone: "text-shell-text/70" },
  trialing: { label: "Free trial", tone: "text-accent-strong" },
  active: { label: "Active", tone: "text-shell-ok" },
  past_due: { label: "Payment due", tone: "text-warning-text" },
};

function formatDate(iso?: string | null): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

const go = (url: string) => { window.location.href = url; };

function TaosgoRow({ account }: { account: Account }) {
  const { status } = account.taosgo;
  const meta = TAOSGO_STATUS[status];
  const trialEnds = formatDate(account.taosgo.trial_ends_at);
  const renews = formatDate(account.taosgo.current_period_end);
  return (
    <Row icon={<Plane size={20} />} title="taOSgo"
      hint={(
        <>
          Secure access to your taOS from any browser, anywhere.
          <span className="mt-0.5 block">
            <span className={`font-semibold ${meta.tone}`}>{meta.label}</span>
            {status === "trialing" && trialEnds && <span className="ml-2">Trial ends {trialEnds}.</span>}
            {status === "active" && renews && <span className="ml-2">Renews {renews}.</span>}
          </span>
        </>
      )}
    >
      {status === "none"
        ? <PillButton onClick={() => go("https://taos.my/taosgo")}>Start 7-day free trial</PillButton>
        : <PillButton onClick={() => go("https://taos.my/account/billing")}>Manage subscription</PillButton>}
    </Row>
  );
}

/** The free name across taOS: no subscription, no address of its own. */
function UsernameRow({ username }: { username?: string | null }) {
  if (username) {
    return <Row icon={<AtSign size={20} />} title="Your taOS username" hint={<><span className="block font-medium text-shell-text">@{username}</span>People use @username to find you in the community and at the apps you share.</>} />;
  }
  return (
    <Row icon={<AtSign size={20} />} title="Claim your free taOS username" hint="Your username is your free identity on taOS: people find you by it in the community and at the apps you share.">
      <PillButton onClick={() => go("https://taos.my/account/username")}>Claim your username</PillButton>
    </Row>
  );
}

export function SignedIn({ account, busy, onSignOut }: { account: Account; busy?: boolean; onSignOut: () => void }) {
  const { username, email } = account;
  const name = username ?? email.split("@")[0] ?? "taOS account";
  return (
    <Group label="taOS account">
      <Row icon={<UserCircle size={24} strokeWidth={1.6} />} title={name} hint={<>{username && <span className="block">@{username}</span>}<span className="block">{email}</span></>}>
        <PillButton icon={LogOut} disabled={busy} onClick={onSignOut}>Disconnect</PillButton>
      </Row>
      <TaosgoRow account={account} />
      <UsernameRow username={username} />
    </Group>
  );
}

const MODES = [
  { id: "signin", label: "Sign in", panelId: "account-form" },
  { id: "register", label: "Create account", panelId: "account-form" },
];

export function SignedOut({ onSignedIn }: { onSignedIn: (account: Account) => void }) {
  const [mode, setMode] = useState<"signin" | "register">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    const result = await (mode === "signin" ? login : register)(email.trim(), password);
    if (!mounted.current) return;
    setBusy(false);
    if (isAuthError(result)) setError(result.message);
    else onSignedIn(result);
  };

  return (
    <Group label="Connect a taOS account">
      <div className="flex min-w-0 flex-1 flex-col gap-3 py-2">
        <PillTabs id="account" label="Account action" tabs={MODES} active={mode} onSelect={(id) => { setMode(id as typeof mode); setError(null); }} />
        <form id="account-form" role="tabpanel" aria-labelledby={`account-tab-${mode}`} onSubmit={submit} className="flex flex-col gap-3">
          <Field id="account-email" label="Email">
            <Input id="account-email" type="email" autoComplete="email" required value={email} placeholder="you@example.com" onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field id="account-password" label="Password" hint={mode === "register" ? "At least 8 characters" : undefined}>
            <Input id="account-password" type="password" required minLength={8} value={password}
              autoComplete={mode === "signin" ? "current-password" : "new-password"} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          {error && <p role="alert" className="m-0 text-[13px] text-warning-text">{error}</p>}
          <div className="flex justify-end">
            <PillButton type="submit" variant="primary" disabled={busy}>{busy ? "Please wait..." : mode === "signin" ? "Sign in" : "Create account"}</PillButton>
          </div>
        </form>
      </div>
    </Group>
  );
}
