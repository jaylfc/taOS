import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { Dialog, PillButton } from "@/components/look";
import { copyText } from "@/lib/clipboard";
import { Field, Input } from "./parts";

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const copy = async () => {
    setState((await copyText(text)) ? "copied" : "failed");
    setTimeout(() => setState("idle"), 1500);
  };
  return (
    <PillButton icon={state === "copied" ? Check : Copy} onClick={() => void copy()} accessibleName={label}>
      {state === "copied" ? "Copied" : state === "failed" ? "Not copied" : "Copy"}
    </PillButton>
  );
}

/** The code somebody types at their first sign-in. */
export function InviteCode({ code, copyLabel }: { code: string; copyLabel: string }) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-2xl bg-shell-surface px-4 py-3">
      <span className="min-w-0 select-text font-mono text-lg tracking-widest [overflow-wrap:anywhere]">{code}</span>
      <CopyButton text={code} label={copyLabel} />
    </div>
  );
}

/** Send a change to a person. Gives the answer, or the words of what went wrong. */
export async function ask(url: string, init: RequestInit, otherwise: string): Promise<{ data: Record<string, unknown> } | { error: string }> {
  try {
    const res = await fetch(url, { credentials: "include", ...init });
    const data = await res.json().catch(() => ({}));
    return res.ok ? { data } : { error: data?.error ?? otherwise };
  } catch {
    return { error: "Network error, please try again." };
  }
}

export function ErrorLine({ children }: { children: string }) {
  return children ? <p role="alert" className="m-0 text-[13px] text-shell-danger">{children}</p> : null;
}

export function AddUserModal({ onClose, onAdded }: { onClose: () => void; onAdded: () => void }) {
  const [username, setUsername] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [code, setCode] = useState<string | null>(null);

  const submit = async () => {
    if (!username.trim() || loading) return;
    setLoading(true);
    setError("");
    const answer = await ask("/auth/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: username.trim() }),
    }, "Failed to add user");
    setLoading(false);
    if ("error" in answer) {
      setError(answer.error);
      return;
    }
    onAdded();
    const invite = answer.data.invite_code;
    if (typeof invite !== "string" || !invite) {
      setError("The answer was unreadable, so there is no invite code to show. If the person is in the list, use Reset password for a new one.");
      return;
    }
    setCode(invite);
  };

  if (code !== null) {
    return (
      <Dialog title="Add user" onClose={onClose} actions={<PillButton variant="primary" onClick={onClose}>Done</PillButton>}>
        <p className="m-0 text-sm text-shell-text/70">Share this invite code with the user. It is shown only once.</p>
        <InviteCode code={code} copyLabel="Copy invite code" />
      </Dialog>
    );
  }
  return (
    <Dialog title="Add user" busy={loading} onClose={onClose}
      actions={(
        <>
          <PillButton onClick={onClose} disabled={loading}>Cancel</PillButton>
          <PillButton variant="primary" onClick={() => void submit()} disabled={loading || !username.trim()}>{loading ? "Adding..." : "Add"}</PillButton>
        </>
      )}
    >
      <Field id="new-username" label="Username" hint="Small letters and no spaces.">
        <Input id="new-username" value={username} placeholder="alice" autoComplete="off" autoCapitalize="none"
          onChange={(e) => setUsername(e.target.value.replace(/\s+/g, "").toLowerCase())}
          onKeyDown={(e) => { if (e.key === "Enter") void submit(); }} />
      </Field>
      <ErrorLine>{error}</ErrorLine>
    </Dialog>
  );
}
