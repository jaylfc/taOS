import { useState, useEffect, useRef, type FormEvent } from "react";
import { LogOut, AlertCircle, Plane, AtSign } from "lucide-react";
import { Button, Card, Input, Label, Tabs, TabsList, TabsTrigger } from "@/components/ui";
import { login, register, isAuthError, type Account, type TaosgoStatus } from "@/lib/account-client";

const TAOSGO_STATUS: Record<TaosgoStatus, { label: string; tone: string }> = {
  none: { label: "Not subscribed", tone: "text-shell-text-tertiary" },
  trialing: { label: "Free trial", tone: "text-sky-400" },
  active: { label: "Active", tone: "text-emerald-400" },
  past_due: { label: "Payment due", tone: "text-amber-400" },
};

function formatDate(iso?: string | null): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? null
    : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

/* ------------------------------------------------------------------ */
/*  taOSgo subscription card                                          */
/* ------------------------------------------------------------------ */

function TaosgoCard({ account }: { account: Account }) {
  const { status } = account.taosgo;
  const meta = TAOSGO_STATUS[status];
  const trialEnds = formatDate(account.taosgo.trial_ends_at);
  const renews = formatDate(account.taosgo.current_period_end);

  return (
    <Card className="p-4">
      <div className="flex items-center justify-between gap-3 mb-2">
        <div className="flex items-center gap-2">
          <Plane size={16} className="text-sky-400" />
          <h3 className="text-sm font-medium">taOSgo</h3>
        </div>
        <span className={`text-xs font-medium ${meta.tone}`}>{meta.label}</span>
      </div>
      <p className="text-xs text-shell-text-tertiary mb-3">
        Secure access to your taOS from any browser, anywhere, with nothing to install.
      </p>
      {status === "trialing" && trialEnds && (
        <p className="text-xs text-shell-text-secondary mb-3">Trial ends {trialEnds}.</p>
      )}
      {status === "active" && renews && (
        <p className="text-xs text-shell-text-secondary mb-3">Renews {renews}.</p>
      )}
      {status === "none" ? (
        <Button size="sm" onClick={() => { window.location.href = "https://taos.my/taosgo"; }}>
          Start 7-day free trial
        </Button>
      ) : (
        <Button
          variant="outline"
          size="sm"
          onClick={() => { window.location.href = "https://taos.my/account/billing"; }}
        >
          Manage subscription
        </Button>
      )}
    </Card>
  );
}

/* ------------------------------------------------------------------ */
/*  Free username card (social identity, no taOSgo, no .taos.my)      */
/* ------------------------------------------------------------------ */

function UsernameCard({ account }: { account: Account }) {
  const { username } = account;

  if (username) {
    return (
      <Card className="p-4">
        <div className="flex items-center gap-2 mb-2">
          <AtSign size={16} className="text-sky-400" />
          <h3 className="text-sm font-medium">Your taOS username</h3>
        </div>
        <p className="text-sm font-medium">@{username}</p>
        <p className="text-xs text-shell-text-tertiary mt-0.5">
          Your free identity across taOS. People use @username to find you in the community, the
          apps you share, and your profile.
        </p>
      </Card>
    );
  }

  return (
    <Card className="p-4">
      <div className="flex items-center gap-2 mb-2">
        <AtSign size={16} className="text-sky-400" />
        <h3 className="text-sm font-medium">Claim your free taOS username</h3>
      </div>
      <p className="text-xs text-shell-text-tertiary mb-3">
        Your username is your free identity on taOS. It is yours at no cost, and it is what people
        use to find you across the community, the apps you share, and your profile.
      </p>
      <Button
        size="sm"
        onClick={() => { window.location.href = "https://taos.my/account/username"; }}
      >
        Claim your username
      </Button>
    </Card>
  );
}

/* ------------------------------------------------------------------ */
/*  Signed-in view                                                    */
/* ------------------------------------------------------------------ */

export function SignedIn({ account, onSignOut }: { account: Account; onSignOut: () => void }) {
  const username = account.username;
  const localPart = account.email.split("@")[0];
  const name = username ?? localPart ?? "taOS account";

  return (
    <div className="space-y-3">
      <Card className="p-4 flex items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium truncate">{name}</p>
          {username && <p className="text-xs text-shell-text-secondary mt-0.5 truncate">@{username}</p>}
          <p className="text-xs text-shell-text-tertiary mt-0.5 truncate">{account.email}</p>
        </div>
        <Button variant="outline" size="sm" onClick={onSignOut} aria-label="Disconnect">
          <LogOut size={14} /> Disconnect
        </Button>
      </Card>
      <TaosgoCard account={account} />
      <UsernameCard account={account} />
    </div>
  );
}

/* ------------------------------------------------------------------ */
/*  Signed-out view (sign in / register)                              */
/* ------------------------------------------------------------------ */

export function SignedOut({ onSignedIn }: { onSignedIn: (account: Account) => void }) {
  const [mode, setMode] = useState<"signin" | "register">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const result = await (mode === "signin" ? login : register)(email.trim(), password);
    if (!mounted.current) return;
    setBusy(false);
    if (isAuthError(result)) setError(result.message);
    else onSignedIn(result);
  };

  return (
    <Card className="p-4">
      <Tabs value={mode} onValueChange={(raw) => { setMode(raw as "signin" | "register"); setError(null); }}>
        <TabsList className="flex gap-2 mb-4" aria-label="Account action">
          <TabsTrigger value="signin">Sign in</TabsTrigger>
          <TabsTrigger value="register">Create account</TabsTrigger>
        </TabsList>
      </Tabs>

      <form onSubmit={submit} className="space-y-3">
        <div>
          <Label htmlFor="account-email" className="text-xs text-shell-text-secondary">Email</Label>
          <Input
            id="account-email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            className="mt-1"
          />
        </div>
        <div>
          <Label htmlFor="account-password" className="text-xs text-shell-text-secondary">Password</Label>
          <Input
            id="account-password"
            type="password"
            autoComplete={mode === "signin" ? "current-password" : "new-password"}
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder={mode === "register" ? "At least 8 characters" : "Your password"}
            className="mt-1"
          />
        </div>

        {error && (
          <p className="text-xs text-amber-400 flex items-center gap-1.5" role="alert">
            <AlertCircle size={12} /> {error}
          </p>
        )}

        <Button type="submit" size="sm" disabled={busy} className="w-full">
          {busy ? "Please wait..." : mode === "signin" ? "Sign in" : "Create account"}
        </Button>
      </form>

      <p className="text-xs text-shell-text-tertiary mt-3 flex items-center gap-1.5">
        Connecting lets your devices share one account.
      </p>
    </Card>
  );
}
