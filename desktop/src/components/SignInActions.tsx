import { useState } from "react";
import { ExternalLink, KeyRound } from "lucide-react";
import { withCsrf } from "@/lib/csrf";
import { PillButton } from "@/components/look";

/**
 * Sign-in card actions for the sign-in broker (tsk-diqs7d).
 *
 * An agent that needs a Claude subscription posts the sign-in URL that
 * `claude setup-token` prints; the broker raises an `auth_broker` notification.
 * This card lets the user open that URL in the system browser (Firefox on
 * taOSmobile) and paste the code it shows back here. The code goes to the
 * broker, never to the agent directly, and only a user session may post it.
 *
 * The server only accepts allowlisted sign-in hosts, and this file checks the
 * same allowlist again before rendering an Open button: a card the user taps
 * must never open a site the agent chose.
 */

/** Must match ALLOWED_SIGNIN_HOSTS in tinyagentos/auth_broker.py. */
const ALLOWED_SIGNIN_HOSTS = new Set(["claude.ai", "console.anthropic.com"]);

function allowedSignInUrl(raw: string): string | null {
  let u: URL;
  try {
    u = new URL(raw);
  } catch {
    return null;
  }
  if (u.protocol !== "https:" || u.username || u.password) return null;
  if (u.port !== "" && u.port !== "443") return null;
  return ALLOWED_SIGNIN_HOSTS.has(u.hostname.toLowerCase()) ? u.hostname.toLowerCase() : null;
}

export function signInPayload(
  data: Record<string, unknown> | undefined,
): { requestId: string; url: string; host: string; agent: string; prompt: string } | null {
  if (!data) return null;
  const requestId = data.request_id;
  const url = data.url;
  if (typeof requestId !== "string" || typeof url !== "string") return null;
  const host = allowedSignInUrl(url);
  if (!host) return null;
  const agent = typeof data.agent === "string" ? data.agent : "An agent";
  const prompt = typeof data.prompt === "string" ? data.prompt : "";
  return { requestId, url, host, agent, prompt };
}

export function SignInActions({
  requestId,
  url,
  host,
  agent,
  onResolved,
}: {
  requestId: string;
  url: string;
  host: string;
  agent: string;
  onResolved?: () => void;
}) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function sendCode() {
    const trimmed = code.trim();
    if (!trimmed) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(
        `/api/auth-broker/requests/${encodeURIComponent(requestId)}/code`,
        withCsrf({
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ code: trimmed }),
          credentials: "include",
        }),
      );
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        setError((data as { detail?: string }).detail ?? `Request failed (${res.status})`);
        setBusy(false);
        return;
      }
      setCode("");
      onResolved?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Network error");
      setBusy(false);
    }
  }

  return (
    <div className="mt-2 space-y-2">
      <p className="text-xs text-shell-text-secondary">
        <span className="font-medium text-shell-text">{agent}</span> needs you to sign in at{" "}
        <span className="font-medium text-shell-text">{host}</span>, then paste the code it shows.
      </p>
      <PillButton
        icon={ExternalLink}
        onClick={() => window.open(url, "_blank", "noopener,noreferrer")}
        aria-label={`Open ${host} sign-in for ${agent}`}
      >
        Open
      </PillButton>
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void sendCode();
        }}
      >
        <input
          type="text"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          autoComplete="off"
          spellCheck={false}
          placeholder="Paste code"
          aria-label={`Sign-in code for ${agent}`}
          className="min-h-11 min-w-0 flex-1 rounded-xl border border-shell-border bg-shell-surface px-3 py-2 text-sm text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent placeholder:text-shell-text-secondary"
        />
        <PillButton
          variant="primary"
          icon={KeyRound}
          type="submit"
          disabled={busy || !code.trim()}
          aria-label={`Send code to ${agent}`}
        >
          Send code
        </PillButton>
      </form>
      {error && (
        <p role="alert" className="text-xs text-shell-danger">
          {error}
        </p>
      )}
    </div>
  );
}
