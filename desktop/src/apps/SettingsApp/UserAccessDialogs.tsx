import { useState } from "react";
import { Check } from "lucide-react";
import { Button, Input, Label } from "@/components/ui";
import { CopyButton, Modal } from "./UserDialogs";

export function ResetPasswordModal({ username, onClose, onReset }: { username: string; onClose: () => void; onReset: () => void }) {
  const [loading, setLoading] = useState(false);
  const [code, setCode] = useState<string | null>(null);
  const [error, setError] = useState("");

  const doReset = async () => {
    setLoading(true);
    try {
      const resp = await fetch(`/auth/users/${encodeURIComponent(username)}/reset`, {
        method: "POST",
        credentials: "include",
      });
      if (!resp.ok) {
        const d = await resp.json().catch(() => ({}));
        setError((d as { error?: string }).error ?? "Failed to reset");
        return;
      }
      const d = await resp.json();
      setCode(d.invite_code);
      onReset();
    } catch {
      setError("Network error, please try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal title={`Reset password for ${username}`} onClose={onClose}>
      {code ? (
        <div className="space-y-3">
          <p className="text-sm text-shell-text-secondary">New invite code for {username}:</p>
          <div className="flex items-center justify-between rounded-lg bg-shell-bg-deep border border-white/10 px-4 py-3">
            <span className="font-mono text-lg tracking-widest text-shell-text">{code}</span>
            <CopyButton text={code} label="Copy reset code" />
          </div>
          <Button className="w-full" onClick={onClose}>Done</Button>
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-sm text-shell-text-secondary">
            This will revoke {username}'s current password and sessions. A new invite code will be generated.
          </p>
          {error && <p className="text-xs text-red-400" role="alert">{error}</p>}
          <div className="flex gap-2 justify-end">
            <Button variant="outline" size="sm" onClick={onClose}>Cancel</Button>
            <Button size="sm" onClick={doReset} disabled={loading}>
              {loading ? "Resetting..." : "Reset password"}
            </Button>
          </div>
        </div>
      )}
    </Modal>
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
    if (!valid) return;
    setLoading(true);
    setError("");
    try {
      const resp = await fetch(`/auth/users/${encodeURIComponent(username)}/password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ current, new: next }),
      });
      if (!resp.ok) {
        const d = await resp.json().catch(() => ({}));
        setError((d as { error?: string }).error ?? "Failed to change password");
        return;
      }
      setDone(true);
    } catch {
      setError("Network error, please try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal title="Change password" onClose={onClose}>
      {done ? (
        <div className="space-y-3">
          <p className="text-sm text-emerald-400 flex items-center gap-2"><Check size={14} /> Password changed.</p>
          <Button className="w-full" onClick={onClose}>Done</Button>
        </div>
      ) : (
        <div className="space-y-3">
          <div>
            <Label htmlFor="pw-current">Current password</Label>
            <Input id="pw-current" type="password" value={current} onChange={(e) => setCurrent(e.target.value)} className="mt-1" autoFocus />
          </div>
          <div>
            <Label htmlFor="pw-new">New password</Label>
            <Input id="pw-new" type="password" value={next} onChange={(e) => setNext(e.target.value)} className="mt-1" />
          </div>
          <div>
            <Label htmlFor="pw-confirm">Confirm</Label>
            <Input
              id="pw-confirm"
              type="password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              className="mt-1"
              aria-invalid={confirm.length > 0 && !matches}
            />
            {confirm.length > 0 && !matches && <p className="text-[11px] text-red-400 mt-1" role="alert">Passwords don't match.</p>}
          </div>
          {error && <p className="text-xs text-red-400" role="alert">{error}</p>}
          <div className="flex gap-2 justify-end">
            <Button variant="outline" size="sm" onClick={onClose}>Cancel</Button>
            <Button size="sm" disabled={!valid || loading} onClick={submit}>
              {loading ? "Saving..." : "Change password"}
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
}

export function DeleteUserModal({ username, onClose, onDeleted }: { username: string; onClose: () => void; onDeleted: () => void }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const doDelete = async () => {
    setLoading(true);
    try {
      const resp = await fetch(`/auth/users/${encodeURIComponent(username)}`, {
        method: "DELETE",
        credentials: "include",
      });
      if (!resp.ok) {
        const d = await resp.json().catch(() => ({}));
        setError((d as { error?: string }).error ?? "Failed to remove user");
        return;
      }
      onDeleted();
      onClose();
    } catch {
      setError("Network error, please try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal title={`Remove ${username}`} onClose={onClose}>
      <div className="space-y-3">
        <p className="text-sm text-shell-text-secondary">
          This will remove {username} and revoke all their sessions. This cannot be undone.
        </p>
        {error && <p className="text-xs text-red-400" role="alert">{error}</p>}
        <div className="flex gap-2 justify-end">
          <Button variant="outline" size="sm" onClick={onClose}>Cancel</Button>
          <Button size="sm" onClick={doDelete} disabled={loading}
            className="bg-red-500/20 text-red-300 hover:bg-red-500/30 border-red-500/30">
            {loading ? "Removing..." : "Remove user"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
