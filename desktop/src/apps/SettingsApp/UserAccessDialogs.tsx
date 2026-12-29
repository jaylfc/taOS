import { useState } from "react";
import { Dialog, PillButton } from "@/components/look";
import { Field, Input } from "./parts";
import { ask, ErrorLine, InviteCode } from "./UserDialogs";

const person = (username: string) => `/auth/users/${encodeURIComponent(username)}`;

export function ResetPasswordModal({ username, onClose, onReset }: { username: string; onClose: () => void; onReset: () => void }) {
  const [loading, setLoading] = useState(false);
  const [code, setCode] = useState<string | null>(null);
  const [error, setError] = useState("");
  const title = `Reset password for ${username}`;

  const doReset = async () => {
    setLoading(true);
    setError("");
    const answer = await ask(`${person(username)}/reset`, { method: "POST" }, "Failed to reset");
    setLoading(false);
    if ("error" in answer) {
      setError(answer.error);
      return;
    }
    onReset();
    const invite = answer.data.invite_code;
    if (typeof invite !== "string" || !invite) {
      setError("The answer was unreadable, so there is no code to show. Reset again for a new one.");
      return;
    }
    setCode(invite);
  };

  if (code !== null) {
    return (
      <Dialog title={title} onClose={onClose} actions={<PillButton variant="primary" onClick={onClose}>Done</PillButton>}>
        <p className="m-0 text-sm text-shell-text/70">New invite code for {username}:</p>
        <InviteCode code={code} copyLabel="Copy reset code" />
      </Dialog>
    );
  }
  return (
    <Dialog title={title} busy={loading} onClose={onClose}
      actions={(
        <>
          <PillButton onClick={onClose} disabled={loading}>Cancel</PillButton>
          <PillButton danger onClick={() => void doReset()} disabled={loading}>{loading ? "Resetting..." : "Reset password"}</PillButton>
        </>
      )}
    >
      <p className="m-0 text-sm text-shell-text/70">
        This will revoke {username}'s current password and sessions. A new invite code will be generated.
      </p>
      <ErrorLine>{error}</ErrorLine>
    </Dialog>
  );
}

export function ChangePasswordModal({ username, onClose }: { username: string; onClose: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [loading, setLoading] = useState(false);

  const matches = next.length > 0 && next === confirm;
  const valid = current.length > 0 && next.length >= 4 && matches;

  const submit = async () => {
    if (!valid || loading) return;
    setLoading(true);
    setError("");
    const answer = await ask(`${person(username)}/password`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current, new: next }),
    }, "Failed to change password");
    setLoading(false);
    if ("error" in answer) setError(answer.error);
    else setDone(true);
  };

  if (done) {
    return (
      <Dialog title="Change password" onClose={onClose} actions={<PillButton variant="primary" onClick={onClose}>Done</PillButton>}>
        <p role="status" className="m-0 text-sm text-shell-ok">Password changed.</p>
      </Dialog>
    );
  }
  return (
    <Dialog title="Change password" busy={loading} onClose={onClose}
      actions={(
        <>
          <PillButton onClick={onClose} disabled={loading}>Cancel</PillButton>
          <PillButton variant="primary" type="submit" form="change-password" disabled={!valid || loading}>{loading ? "Saving..." : "Change password"}</PillButton>
        </>
      )}
    >
      <form id="change-password" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <Field id="pw-current" label="Current password">
          <Input id="pw-current" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </Field>
        <Field id="pw-new" label="New password" hint="At least 4 characters">
          <Input id="pw-new" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        </Field>
        <Field id="pw-confirm" label="Confirm">
          <Input id="pw-confirm" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
            aria-invalid={confirm.length > 0 && !matches} />
        </Field>
        <ErrorLine>{confirm.length > 0 && !matches ? "Passwords don't match." : error}</ErrorLine>
      </form>
    </Dialog>
  );
}

export function DeleteUserModal({ username, onClose, onDeleted }: { username: string; onClose: () => void; onDeleted: () => void }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const doDelete = async () => {
    setLoading(true);
    setError("");
    const answer = await ask(person(username), { method: "DELETE" }, "Failed to remove user");
    setLoading(false);
    if ("error" in answer) {
      setError(answer.error);
      return;
    }
    onDeleted();
    onClose();
  };

  return (
    <Dialog title={`Remove ${username}`} busy={loading} onClose={onClose}
      actions={(
        <>
          <PillButton onClick={onClose} disabled={loading}>Cancel</PillButton>
          <PillButton danger onClick={() => void doDelete()} disabled={loading}>{loading ? "Removing..." : "Remove user"}</PillButton>
        </>
      )}
    >
      <p className="m-0 text-sm text-shell-text/70">
        This will remove {username} and revoke all their sessions. This cannot be undone.
      </p>
      <ErrorLine>{error}</ErrorLine>
    </Dialog>
  );
}
