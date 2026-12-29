import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { copyText } from "@/lib/clipboard";
import {
  fetchProjectInvites,
  revokeProjectInvite,
  type PendingInvite,
} from "./PendingInvites";
import { SCOPE_PRESETS, INTERVAL_PRESETS, MintResult, AgentKind, CLOUD_AGENT_NOTE, NOT_REACHABLE, mintErrorMessage, inviteUrl } from "./invite/presets";
import { InviteResult } from "./invite/InviteResult";
import { InvitePending } from "./invite/InvitePending";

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

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Invite external agent"
      className="fixed inset-0 z-[10001] bg-black/50 flex items-center justify-center p-4"
    >
      <form
        onSubmit={onSubmit}
        className="bg-zinc-900 text-zinc-100 p-4 rounded shadow w-full max-w-lg space-y-3 max-h-[90vh] overflow-y-auto"
      >
        <h3 className="text-lg font-semibold">Invite external agent</h3>

        {result ? (
          <InviteResult link={link} pin={result.pin} instruction={instruction} copy={copy} onDone={() => { setResult(null); onClose(); }} />
        ) : (
          <>
            <fieldset className="border border-zinc-800 p-2 rounded">
              <legend className="text-xs px-1">Where does the agent run?</legend>
              <div className="flex flex-col gap-1 sm:flex-row sm:gap-4">
                <label className="flex items-center gap-2 text-sm py-0.5">
                  <input
                    type="radio"
                    name="invite-agent-kind"
                    value="agent"
                    checked={!cloud}
                    onChange={() => chooseKind("agent")}
                  />
                  <span>Agent on my own network</span>
                </label>
                <label className="flex items-center gap-2 text-sm py-0.5">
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
              {cloud && <p className="text-xs text-amber-300 mt-1">{CLOUD_AGENT_NOTE}</p>}
            </fieldset>

            <fieldset className="border border-zinc-800 p-2 rounded">
              <legend className="text-xs px-1">What it may do</legend>
              {SCOPE_PRESETS.map((s) => (
                <label key={s.value} className="flex items-center gap-2 text-sm py-0.5">
                  <input
                    type="checkbox"
                    checked={scopes[s.value]}
                    disabled={s.disabled}
                    onChange={(e) => setScopes((prev) => ({ ...prev, [s.value]: e.target.checked }))}
                    aria-label={`Scope ${s.label}`}
                  />
                  <span>{s.label}</span>
                  {s.disabled && s.hint && (
                    <span className="text-[10px] text-zinc-400">({s.hint})</span>
                  )}
                </label>
              ))}
              <p className="text-[11px] text-zinc-400 mt-1">
                Lead is assigned after the agent registers. Set it from the
                project&apos;s members view.
              </p>
            </fieldset>

            <fieldset className="border border-zinc-800 p-2 rounded">
              <legend className="text-xs px-1">How often it checks in</legend>
              <div className="flex flex-wrap gap-2 mb-2">
                {INTERVAL_PRESETS.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    onClick={() => setIntervalSecs(p.secs)}
                    className={
                      intervalSecs === p.secs
                        ? "text-xs px-2 py-1 rounded bg-blue-600 text-zinc-100"
                        : "text-xs px-2 py-1 rounded bg-zinc-800 hover:bg-zinc-700"
                    }
                    aria-label={`Set interval ${p.label}`}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
              <label className="block text-sm">
                Seconds
                <input
                  type="number"
                  min={0}
                  value={intervalSecs}
                  onChange={(e) => setIntervalSecs(Number(e.target.value) || 0)}
                  className="w-full mt-1 px-2 py-1 bg-zinc-800 rounded"
                  aria-label="How often it checks in, in seconds"
                />
              </label>
            </fieldset>

            <label className="flex items-center gap-2 text-sm">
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
              <p id="invite-cloud-approval-why" className="text-xs text-zinc-400">
                A cloud agent always waits until you approve it.
              </p>
            )}

            {error && <div role="alert" className="text-red-400 text-xs">{error}</div>}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={onClose}
                disabled={submitting}
                className="px-3 py-1 text-sm disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="px-3 py-1 bg-blue-600 rounded text-sm"
              >
                {submitting ? "Creating…" : "Create invite"}
              </button>
            </div>
          </>
        )}

        <InvitePending pending={pending} now={now} onRevoke={onRevoke} />
      </form>
    </div>,
    document.body,
  );
}
