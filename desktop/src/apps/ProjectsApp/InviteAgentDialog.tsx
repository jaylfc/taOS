import { useEffect, useMemo, useState } from "react";
import { copyText } from "@/lib/clipboard";
import {
  fetchProjectInvites,
  revokeProjectInvite,
  type PendingInvite,
} from "./PendingInvites";
import { SCOPE_PRESETS, INTERVAL_PRESETS, MintResult, AgentKind, CLOUD_AGENT_NOTE, NOT_REACHABLE, mintErrorMessage, inviteUrl } from "./invite/presets";
import { InviteResult } from "./invite/InviteResult";
import { InvitePending } from "./invite/InvitePending";
import { Dialog, PillButton } from "@/components/look";
import { CHECK, FIELD, GROUP, LABEL } from "./shell/form";

export function InviteAgentDialog({
  projectId,
  onClose,
  onMinted,
}: {
  projectId: string;
  onClose: () => void;
  onMinted?: () => void;
}) {
  const [scopes, setScopes] = useState<Record<string, boolean>>(() => {
    const init: Record<string, boolean> = {};
    for (const s of SCOPE_PRESETS) init[s.value] = s.defaultOn;
    return init;
  });
  const [kind, setKind] = useState<AgentKind>("agent");
  const [manualApproval, setManualApproval] = useState(false);
  const [intervalSecs, setIntervalSecs] = useState(1800);
  const cloud = kind === "cloud_agent";

  const chooseKind = (next: AgentKind) => {
    if (next === kind) return;
    setKind(next);
    // A cloud agent always waits for manual approval and checks in every 15 minutes.
    setManualApproval(next === "cloud_agent");
    setIntervalSecs(next === "cloud_agent" ? 900 : 1800);
  };
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<MintResult | null>(null);
  const [pending, setPending] = useState<PendingInvite[]>([]);
  const [now, setNow] = useState(() => Math.floor(Date.now() / 1000));

  const refreshPending = () => {
    void fetchProjectInvites(projectId).then(setPending);
  };

  useEffect(() => {
    refreshPending();
  }, [projectId]);

  useEffect(() => {
    const t = setInterval(() => setNow(Math.floor(Date.now() / 1000)), 1000);
    return () => clearInterval(t);
  }, []);

  const buildScopes = (): string[] => {
    const out = new Set<string>();
    out.add("project_tasks");
    for (const s of SCOPE_PRESETS) {
      if (s.disabled) continue;
      if (scopes[s.value]) out.add(s.value);
    }
    return [...out];
  };

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      const body = {
        scopes: buildScopes(),
        approval_mode: manualApproval ? ("manual" as const) : ("auto" as const),
        check_interval_secs: intervalSecs,
        kind,
      };
      const r = await fetch(`/api/projects/${projectId}/invites`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!r.ok) {
        const text = await r.text().catch(() => r.statusText);
        throw new Error(mintErrorMessage(r.status, text));
      }
      const data = (await r.json()) as MintResult;
      setResult(data);
      refreshPending();
      onMinted?.();
    } catch (err) {
      setError(
        err instanceof Error && err.message.startsWith(NOT_REACHABLE) ? err.message : String(err),
      );
    } finally {
      setSubmitting(false);
    }
  };

  const onRevoke = async (inviteId: string) => {
    const ok = await revokeProjectInvite(projectId, inviteId);
    if (!ok) {
      setError(`Failed to revoke invite ${inviteId}`);
      return;
    }
    refreshPending();
  };

  const copy = async (text: string) => {
    await copyText(text);
  };

  // The server returns a relay link for a cloud agent; otherwise the link is
  // built from the address this page was opened on, as before.
  const link = result ? result.invite_url || inviteUrl(result.invite_id) : "";

  const instruction = useMemo(() => {
    if (!result) return "";
    return `Fetch ${link} and redeem with PIN ${result.pin}; follow the returned JSON instructions to join the taOS project.`;
  }, [result, link]);

  return (
    <Dialog title="Invite external agent" onClose={onClose} busy={submitting || !!result} className="w-[32rem]">
      <form onSubmit={onSubmit} className="flex flex-col gap-3 text-shell-text">
        
        {result ? (
          <InviteResult link={link} pin={result.pin} instruction={instruction} copy={copy} onDone={() => { setResult(null); onClose(); }} />
        ) : (
          <>
            <fieldset className={GROUP}>
              <legend className={`${LABEL} float-left mb-1 w-full`}>Where does the agent run?</legend>
              <div className="flex flex-col gap-1 sm:flex-row sm:gap-4">
                <label className={CHECK}>
                  <input
                    type="radio"
                    name="invite-agent-kind"
                    value="agent"
                    checked={!cloud}
                    onChange={() => chooseKind("agent")}
                  />
                  <span>Agent on my own network</span>
                </label>
                <label className={CHECK}>
                  <input
                    type="radio"
                    name="invite-agent-kind"
                    value="cloud_agent"
                    checked={cloud}
                    onChange={() => chooseKind("cloud_agent")}
                  />
                  <span>Cloud agent</span>
                </label>
              </div>
              {cloud && <p className="text-xs text-shell-text mt-1">{CLOUD_AGENT_NOTE}</p>}
            </fieldset>

            <fieldset className={GROUP}>
              <legend className={`${LABEL} float-left mb-1 w-full`}>What it may do</legend>
              {SCOPE_PRESETS.map((s) => (
                <label key={s.value} className={CHECK}>
                  <input
                    type="checkbox"
                    checked={scopes[s.value]}
                    disabled={s.disabled}
                    onChange={(e) => setScopes((prev) => ({ ...prev, [s.value]: e.target.checked }))}
                    aria-label={`Scope ${s.label}`}
                  />
                  <span>{s.label}</span>
                  {s.disabled && s.hint && (
                    <span className="text-[10px] text-shell-text/70">({s.hint})</span>
                  )}
                </label>
              ))}
              <p className="text-[11px] text-shell-text/70 mt-1">
                Lead is assigned after the agent registers. Set it from the
                project&apos;s members view.
              </p>
            </fieldset>

            <fieldset className={GROUP}>
              <legend className={`${LABEL} float-left mb-1 w-full`}>How often it checks in</legend>
              <div className="flex flex-wrap gap-2 mb-2">
                {INTERVAL_PRESETS.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    onClick={() => setIntervalSecs(p.secs)}
                    className={
                      intervalSecs === p.secs
                        ? "min-h-8 rounded-full bg-accent px-3 text-xs font-semibold text-on-accent max-md:min-h-11"
                        : "min-h-8 rounded-full bg-shell-surface-active px-3 text-xs font-semibold max-md:min-h-11"
                    }
                    aria-label={`Set interval ${p.label}`}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
              <label className={LABEL}>
                Seconds
                <input
                  type="number"
                  min={0}
                  value={intervalSecs}
                  onChange={(e) => setIntervalSecs(Number(e.target.value) || 0)}
                  className={FIELD}
                  aria-label="How often it checks in, in seconds"
                />
              </label>
            </fieldset>

            <label className={CHECK}>
              <input
                type="checkbox"
                checked={manualApproval}
                disabled={cloud}
                onChange={(e) => setManualApproval(e.target.checked)}
                aria-label="Require manual approval"
                aria-describedby={cloud ? "invite-cloud-approval-why" : undefined}
              />
              <span>Require manual approval</span>
            </label>
            {cloud && (
              <p id="invite-cloud-approval-why" className="text-xs text-shell-text/70">
                A cloud agent always waits until you approve it.
              </p>
            )}

            {error && <div role="alert" className="text-shell-danger text-xs">{error}</div>}
            <div className="flex justify-end gap-2">
              <PillButton
                type="button"
                onClick={onClose}
                disabled={submitting}
              >
                Cancel
              </PillButton>
              <PillButton
                type="submit"
                disabled={submitting}
               variant="primary">
                {submitting ? "Creating…" : "Create invite"}
              </PillButton>
            </div>
          </>
        )}

        <InvitePending pending={pending} now={now} onRevoke={onRevoke} />
      </form>
    </Dialog>
  );
}
