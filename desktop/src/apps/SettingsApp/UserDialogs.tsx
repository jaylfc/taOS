import { useState, useEffect, useRef, type ReactNode } from "react";
import { Check, Copy, X } from "lucide-react";
import { Button, Input, Label } from "@/components/ui";
import { copyText } from "@/lib/clipboard";

/* ------------------------------------------------------------------ */
/*  Sub-components                                                     */
/* ------------------------------------------------------------------ */

export function CopyButton({ text, label }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    const ok = await copyText(text);
    if (ok) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  };
  return (
    <button
      onClick={copy}
      className="inline-flex items-center gap-1 text-xs text-shell-text-secondary hover:text-shell-text transition-colors"
      aria-label={label ?? `Copy ${text}`}
    >
      {copied ? <Check size={12} className="text-emerald-400" /> : <Copy size={12} />}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

export function Modal({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div ref={ref} className="bg-shell-surface border border-white/10 rounded-xl p-6 w-full max-w-sm shadow-xl">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-base font-semibold">{title}</h3>
          <button onClick={onClose} className="text-shell-text-tertiary hover:text-shell-text" aria-label="Close">
            <X size={16} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function AddUserModal({ onClose, onAdded }: { onClose: () => void; onAdded: () => void }) {
  const [username, setUsername] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [code, setCode] = useState<string | null>(null);

  const submit = async () => {
    if (!username.trim()) return;
    setLoading(true);
    setError("");
    try {
      const resp = await fetch("/auth/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ username: username.trim() }),
      });
      if (!resp.ok) {
        const d = await resp.json().catch(() => ({}));
        setError((d as { error?: string }).error ?? "Failed to add user");
        return;
      }
      const d = await resp.json();
      setCode(d.invite_code);
      onAdded();
    } catch {
      setError("Network error, please try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal title="Add user" onClose={onClose}>
      {code ? (
        <div className="space-y-3">
          <p className="text-sm text-shell-text-secondary">Share this invite code with the user. It is shown only once.</p>
          <div className="flex items-center justify-between rounded-lg bg-shell-bg-deep border border-white/10 px-4 py-3">
            <span className="font-mono text-lg tracking-widest text-shell-text">{code}</span>
            <CopyButton text={code} label="Copy invite code" />
          </div>
          <Button className="w-full" onClick={onClose}>Done</Button>
        </div>
      ) : (
        <div className="space-y-3">
          <div>
            <Label htmlFor="new-username">Username</Label>
            <Input
              id="new-username"
              autoFocus
              value={username}
              onChange={(e) => setUsername(e.target.value.replace(/\s+/g, "").toLowerCase())}
              placeholder="alice"
              className="mt-1"
              onKeyDown={(e) => { if (e.key === "Enter") submit(); }}
            />
          </div>
          {error && <p className="text-xs text-red-400" role="alert">{error}</p>}
          <div className="flex gap-2 justify-end">
            <Button variant="outline" size="sm" onClick={onClose}>Cancel</Button>
            <Button size="sm" onClick={submit} disabled={loading || !username.trim()}>
              {loading ? "Adding..." : "Add"}
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
}
