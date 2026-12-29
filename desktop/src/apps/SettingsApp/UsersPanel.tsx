import { useRef, useState } from "react";
import { Check, KeyRound } from "lucide-react";
import { PillButton } from "@/components/look";
import { Field, Group, Input, Loading, Problem, Row, Spot } from "./parts";
import { PeopleCard, type UserRecord } from "./PeopleCard";
import { StaySignedIn } from "./StaySignedIn";
import { ask, ErrorLine } from "./UserDialogs";
import { ChangePasswordModal } from "./UserAccessDialogs";
import { isObject, useRead } from "./use-read";

function Profile({ user, onSaved }: { user: UserRecord; onSaved: () => void }) {
  const [fullName, setFullName] = useState(user.full_name ?? "");
  const [email, setEmail] = useState(user.email ?? "");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState("");
  // counts what is typed: "Saved" is only true of the words that were sent
  const edits = useRef(0);
  const edit = (set: (value: string) => void, value: string) => {
    edits.current += 1;
    set(value);
    setSaved(false);
  };

  const save = async () => {
    const sent = edits.current;
    setSaving(true);
    setError("");
    const answer = await ask(`/auth/users/${encodeURIComponent(user.username)}/profile`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ full_name: fullName, email }),
    }, "Save failed");
    setSaving(false);
    if ("error" in answer) {
      setError(answer.error);
      return;
    }
    if (sent === edits.current) {
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    }
    onSaved();
  };

  return (
    <Spot id="users.profile">
      <Group title="Your name and email">
        <form className="flex min-w-0 flex-1 flex-col gap-3 py-2" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <Field id="acct-username" label="Username" hint="Username cannot be changed.">
            <Input id="acct-username" value={user.username} readOnly />
          </Field>
          <Field id="acct-fullname" label="Full name">
            <Input id="acct-fullname" value={fullName} placeholder="Your name" autoComplete="name" onChange={(e) => edit(setFullName, e.target.value)} />
          </Field>
          <Field id="acct-email" label="Email">
            <Input id="acct-email" type="email" value={email} placeholder="you@example.com" autoComplete="email" onChange={(e) => edit(setEmail, e.target.value)} />
          </Field>
          <ErrorLine>{error}</ErrorLine>
          <div className="flex justify-end">
            <PillButton type="submit" icon={saved ? Check : undefined} disabled={saving}>{saving ? "Saving..." : saved ? "Saved" : "Save changes"}</PillButton>
          </div>
        </form>
      </Group>
    </Spot>
  );
}

export function UsersSection() {
  const { data, failed, busy, reload } = useRead("/auth/status", (b) =>
    isObject(b) ? { multiUser: !!b.multi_user, user: isObject(b.user) ? (b.user as unknown as UserRecord) : null } : null);
  const [changing, setChanging] = useState(false);
  const [profileSaves, setProfileSaves] = useState(0);
  const user = data?.user;
  return (
    <section aria-label="Users and account settings">
      {failed && <Problem role="status" onRetry={reload}>Could not read your account.</Problem>}
      {!data && busy && <Loading />}
      {data && !user && <p className="m-0 mb-5 text-sm text-shell-text/70">Nobody is signed in on this device.</p>}
      {user && <Profile key={user.username} user={user} onSaved={() => { setProfileSaves((n) => n + 1); void reload(); }} />}
      {user && (
        <Group label="Password">
          <Row title="Change password" setting="users.password" hint="You need your current one.">
            <PillButton icon={KeyRound} accessibleName="Change password" onClick={() => setChanging(true)}>Change</PillButton>
          </Row>
        </Group>
      )}
      <StaySignedIn />
      {user?.is_admin && <PeopleCard me={user.username} multiUser={!!data?.multiUser} stamp={profileSaves} />}
      {changing && user && <ChangePasswordModal username={user.username} onClose={() => setChanging(false)} />}
    </section>
  );
}
