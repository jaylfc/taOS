import { useState, useEffect, useRef } from "react";
import { AlertCircle, UserCircle } from "lucide-react";
import { Button, Card, Label } from "@/components/ui";
import { withCsrf } from "@/lib/csrf";
import { CountrySelect } from "@/components/CountrySelect";

/* ------------------------------------------------------------------ */
/*  This-device (local) identity                                      */
/* ------------------------------------------------------------------ */

interface LocalUser {
  username?: string;
  full_name?: string;
  email?: string;
  is_admin?: boolean;
}

/** The account you are signed into on THIS device (the controller's own user),
 *  read from /auth/status. Distinct from the taos.my cloud account below, and
 *  shown even when the cloud account is unreachable so you always know who you
 *  are signed in as. Renders nothing when signed out or the host is unreachable
 *  (the cloud card already surfaces connectivity). */
export function LocalAccountCard() {
  const [user, setUser] = useState<LocalUser | null>(null);
  const mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);
  useEffect(() => {
    (async () => {
      try {
        const res = await fetch("/auth/status", { credentials: "include" });
        if (!res.ok) return;
        const data = await res.json();
        if (mounted.current && data?.authenticated && data?.user) setUser(data.user);
      } catch {
        // Host unreachable; the cloud card surfaces connectivity, so stay quiet.
      }
    })();
  }, []);

  if (!user) return null;
  const name = user.full_name?.trim() || user.username || "Signed in";
  const meta = [
    user.username ? `@${user.username}` : null,
    user.email || null,
    user.is_admin ? "Admin" : null,
  ].filter(Boolean).join(" · ");

  return (
    <Card className="p-4 mb-3 flex items-center gap-3">
      <UserCircle size={20} className="text-shell-text-secondary shrink-0" />
      <div className="min-w-0">
        <p className="text-sm font-medium truncate">{name}</p>
        {meta && <p className="text-xs text-shell-text-tertiary mt-0.5 truncate">{meta}</p>}
        <p className="text-xs text-shell-text-tertiary mt-0.5">Signed in on this device</p>
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------------ */
/*  Country                                                           */
/* ------------------------------------------------------------------ */

/** The person's country. Some model licences do not apply in every country,
 *  and the Store only lets one of those install once it knows yours. Set by
 *  the person here, or when the Store asks at install time; never guessed
 *  from the network address. */
export function CountryCard() {
  const [username, setUsername] = useState<string | null>(null);
  const [country, setCountry] = useState("");
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);

  useEffect(() => {
    (async () => {
      try {
        const res = await fetch("/auth/status", { credentials: "include" });
        if (!res.ok) return;
        const data = await res.json();
        if (mounted.current && data?.authenticated && data?.user) {
          setUsername(String(data.user.username ?? ""));
          const c = String(data.user.country ?? "");
          setCountry(c);
          setSaved(c);
        }
      } catch {
        // Host unreachable; the cloud card surfaces connectivity.
      }
    })();
  }, []);

  if (!username) return null;

  const save = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    setStatus("");
    try {
      const res = await fetch(`/auth/users/${encodeURIComponent(username)}/profile`, withCsrf({
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ country }),
      }));
      const body = await res.json().catch(() => null);
      if (!mounted.current) return;
      if (!res.ok || !body?.ok) {
        setError(body?.error || "Could not save your country.");
        return;
      }
      setSaved(country);
      setStatus(country ? "Country saved." : "Country cleared.");
    } catch {
      if (mounted.current) setError("Could not reach taOS. Check the connection and try again.");
    } finally {
      if (mounted.current) setBusy(false);
    }
  };

  return (
    <Card className="p-4 mb-3">
      <Label htmlFor="account-country" className="text-sm font-medium">Country</Label>
      <p className="text-xs text-shell-text-tertiary mt-1 mb-3">
        Some model licences only apply in certain countries. The Store checks this
        before installing one. It is never guessed from your network address.
      </p>
      <CountrySelect id="account-country" value={country} onChange={setCountry} disabled={busy} />
      {error && (
        <p className="text-xs text-amber-400 flex items-center gap-1.5 mt-3" role="alert">
          <AlertCircle size={12} /> {error}
        </p>
      )}
      <p aria-live="polite" className="sr-only">{status}</p>
      {status && <p className="text-xs text-emerald-400 mt-3">{status}</p>}
      <div className="mt-3">
        <Button type="button" onClick={save} disabled={busy || country === saved}>
          {busy ? "Saving..." : "Save country"}
        </Button>
      </div>
    </Card>
  );
}
