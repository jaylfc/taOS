import { useEffect, useState } from "react";
import {
  fetchShellProfile,
  revokeShellRule,
  setShellRule,
  type ShellEffect,
  type ShellProfile,
} from "@/lib/taos-agent-shell-api";
import { PillButton } from "@/components/look";
import { HEADING } from "./look";

/* ------------------------------------------------------------------ */
/*  TaosAgentShellTab                                                  */
/*  The shell commands the user has allowed or denied for the taOS    */
/*  Agent (Claude Code harness), built up as the agent asks.          */
/* ------------------------------------------------------------------ */

export function TaosAgentShellTab() {
  const [profile, setProfile] = useState<ShellProfile | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    fetchShellProfile()
      .then((p) => { setProfile(p); setLoadErr(null); })
      .catch((e: any) => setLoadErr(String(e?.message ?? e)));
  }, []);

  async function run(rule: string, action: () => Promise<ShellProfile>) {
    setBusy(rule);
    setActionErr(null);
    try {
      setProfile(await action());
    } catch (e: any) {
      setActionErr(String(e?.message ?? e));
    } finally {
      setBusy(null);
    }
  }

  if (loadErr) {
    return (
      <div className="text-sm text-shell-danger" role="alert">
        Failed to load shell permissions: {loadErr}
      </div>
    );
  }
  if (!profile) return <div className="text-sm text-shell-text/70">Loading…</div>;

  function ruleList(effect: ShellEffect, label: string, rules: string[]) {
    const flip: ShellEffect = effect === "allow" ? "deny" : "allow";
    return (
      <section aria-label={label}>
        <h3 className={`${HEADING} mb-2`}>{label}</h3>
        {rules.length === 0 ? (
          <p className="m-0 text-sm text-shell-text/70">None.</p>
        ) : (
          <ul className="flex flex-col gap-1">
            {rules.map((rule) => (
              <li key={rule} className="flex flex-wrap items-center gap-2 text-xs">
                <code className="rounded-full bg-shell-surface-active px-3 py-1 [overflow-wrap:anywhere]">{rule}</code>
                <PillButton
                  onClick={() => run(rule, () => setShellRule(rule, flip))}
                  disabled={busy === rule}
                  accessibleName={`${flip === "allow" ? "Allow" : "Deny"} ${rule}`}
                >
                  {flip === "allow" ? "Allow" : "Deny"}
                </PillButton>
                <PillButton
                  danger
                  onClick={() => run(rule, () => revokeShellRule(rule))}
                  disabled={busy === rule}
                  accessibleName={`Revoke ${rule}`}
                >
                  Revoke
                </PillButton>
              </li>
            ))}
          </ul>
        )}
      </section>
    );
  }

  const waiting = Object.keys(profile.asked);

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm">
        When the agent wants a shell command you have not decided yet, it asks you in the chat
        and in Decisions. Your answers build this list. A program on its own covers all of its
        subcommands. Revoke a rule and the agent asks again next time. <code>git push</code> and{" "}
        <code>gh</code> are always blocked.
      </p>
      {ruleList("allow", "Allowed commands", profile.allow)}
      {ruleList("deny", "Denied commands", profile.deny)}
      {waiting.length > 0 && (
        <section aria-label="Waiting for your answer">
          <h3 className={`${HEADING} mb-2`}>Waiting for your answer</h3>
          <ul className="flex flex-wrap gap-2">
            {waiting.map((rule) => (
              <li key={rule}>
                <code className="text-xs rounded-full bg-shell-surface-active px-3 py-1 [overflow-wrap:anywhere]">{rule}</code>
              </li>
            ))}
          </ul>
        </section>
      )}
      {actionErr && <div className="text-sm text-shell-danger">{actionErr}</div>}
    </div>
  );
}
