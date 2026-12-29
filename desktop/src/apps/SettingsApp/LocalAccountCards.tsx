import { useState } from "react";
import { UserCircle } from "lucide-react";
import { PillButton } from "@/components/look";
import { withCsrf } from "@/lib/csrf";
import { CountrySelect } from "@/components/CountrySelect";
import { Group, Row } from "./parts";

export interface LocalUser {
  username?: string;
  full_name?: string;
  email?: string;
  is_admin?: boolean;
  has_pin?: boolean;
  country?: string;
}

/** The account you are signed in with on THIS device (the controller's own
 *  user). Not the taos.my account below it. */
export function LocalAccountCard({ user }: { user: LocalUser }) {
  const name = user.full_name?.trim() || user.username || "Signed in";
  const meta = [user.username ? `@${user.username}` : null, user.email || null, user.is_admin ? "Admin" : null].filter(Boolean).join(" · ");
  return (
    <Group title="This device">
      <Row icon={<UserCircle size={24} strokeWidth={1.6} />} title={name} hint={<>{meta && <span className="block">{meta}</span>}Signed in on this device</>} />
    </Group>
  );
}

/** The person's country. Some model licences do not apply in every country,
 *  and the Store only lets one of those install once it knows yours. Set by
 *  the person here, or when the Store asks at install time; never guessed
 *  from the network address. */
export function CountryCard({ user }: { user: LocalUser }) {
  const [country, setCountry] = useState(user.country ?? "");
  const [saved, setSaved] = useState(user.country ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const username = user.username;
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
      if (!res.ok || !body?.ok) {
        setError(body?.error || "Could not save your country.");
        setCountry(saved);
        return;
      }
      setSaved(country);
      setStatus(country ? "Country saved." : "Country cleared.");
    } catch {
      setError("Could not reach taOS. Check the connection and try again.");
      setCountry(saved);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Group label="Where you are">
      <Row title="Country" setting="account.country" htmlFor="account-country" stack
        hint="Some model licences only count in certain countries. The Store asks this before it installs one. It is never guessed from your network address.">
        <div className="flex w-full flex-wrap items-center gap-2">
          <div className="min-w-0 flex-[1_1_12rem]">
            <CountrySelect id="account-country" value={country} onChange={(c) => { setCountry(c); setStatus(""); }} disabled={busy} />
          </div>
          <PillButton onClick={() => void save()} disabled={busy || country === saved}>{busy ? "Saving..." : "Save country"}</PillButton>
        </div>
        {error && <p role="alert" className="m-0 w-full text-[13px] text-warning-text">{error}</p>}
        <p aria-live="polite" className={status ? "m-0 w-full text-[13px] text-shell-ok" : "sr-only"}>{status}</p>
      </Row>
    </Group>
  );
}
