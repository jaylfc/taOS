import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { copyText } from "@/lib/clipboard";
import {
  fetchProjectInvites,
  formatCountdown,
  revokeProjectInvite,
  statusChipClass,
  statusChipLabel,
  type PendingInvite,
} from "./PendingInvites";

const SCOPE_PRESETS: { value: string; label: string; defaultOn: boolean; disabled?: boolean; hint?: string }[] = [
  { value: "project_tasks", label: "See and work on tasks", defaultOn: true, disabled: true, hint: "required for project invites" },
  { value: "project_tasks_create", label: "Add new tasks", defaultOn: false, hint: "author NEW cards. project_tasks alone is read, lifecycle and comments only" },
  { value: "canvas_read", label: "See the canvas", defaultOn: true },
  { value: "canvas_write", label: "Draw on the canvas", defaultOn: true },
  { value: "files_read", label: "Read files", defaultOn: true, hint: "read the project's Files" },
  { value: "files_write", label: "Add and change files", defaultOn: false, hint: "add or edit files in the project's Files" },
];

const scopeLabel = (scope: string) => SCOPE_PRESETS.find((s) => s.value === scope)?.label ?? scope;

const INTERVAL_PRESETS: { label: string; secs: number }[] = [
  { label: "5m", secs: 300 },
  { label: "15m", secs: 900 },
  { label: "30m", secs: 1800 },
  { label: "1h", secs: 3600 },
  { label: "6h", secs: 21600 },
];

interface MintResult {
  invite_id: string;
  pin: string;
  expires_ts: number;
  scopes: string[];
  approval_mode: "auto" | "manual";
  check_interval_secs: number;
  invite_url?: string | null;
}

type AgentKind = "agent" | "cloud_agent";

const CLOUD_AGENT_NOTE =
  "This agent runs on another company's computers. Everything it may read here leaves your home.";
const NOT_REACHABLE = "this taOS is not reachable from the internet";

// The server's refusal for a cloud agent comes back as {"error": "..."}; show
// that sentence alone. Anything else keeps the status and the raw answer.
function mintErrorMessage(status: number, text: string): string {
  try {
    const parsed = JSON.parse(text) as { error?: unknown };
    if (typeof parsed.error === "string" && parsed.error.startsWith(NOT_REACHABLE)) {
      return parsed.error;
    }
  } catch {
    // not JSON
  }
  return `${status}: ${text}`;
}

function inviteUrl(inviteId: string): string {
  return `${window.location.origin}/i/${inviteId}`;
}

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
          <section className="space-y-3" aria-label="Invite result">
            <div className="space-y-1">
              <div className="text-xs text-zinc-400">Invite URL</div>
              <div className="flex items-center gap-2">
                <code className="text-sm break-all bg-zinc-800 rounded px-2 py-1 flex-1">
                  {link}
                </code>
                <button
                  type="button"
                  onClick={() => copy(link)}
                  className="text-xs px-2 py-1 bg-zinc-800 rounded hover:bg-zinc-700"
                  aria-label="Copy invite URL"
                >
                  Copy
                </button>
              </div>
            </div>
            <div className="space-y-1">
              <div className="text-xs text-zinc-400">PIN (shown once)</div>
              <div className="flex items-center gap-2">
                <div className="text-4xl font-bold tracking-widest tabular-nums">{result.pin}</div>
                <button
                  type="button"
                  onClick={() => copy(result.pin)}
                  className="text-xs px-2 py-1 bg-zinc-800 rounded hover:bg-zinc-700"
                  aria-label="Copy PIN"
                >
                  Copy
                </button>
              </div>
            </div>
            <div className="space-y-1">
              <div className="text-xs text-zinc-400">Agent instruction</div>
              <div className="flex items-start gap-2">
                <code className="text-xs break-all bg-zinc-800 rounded px-2 py-1 flex-1">{instruction}</code>
                <button
                  type="button"
                  onClick={() => copy(instruction)}
                  className="text-xs px-2 py-1 bg-zinc-800 rounded hover:bg-zinc-700 whitespace-nowrap"
                  aria-label="Copy instruction"
                >
                  Copy
                </button>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                setResult(null);
                onClose();
              }}
              className="px-3 py-1 text-sm bg-zinc-800 rounded hover:bg-zinc-700"
            >
              Done
            </button>
          </section>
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

        <section className="border-t border-zinc-800 pt-3" aria-label="Pending invites">
          <h4 className="text-sm font-medium text-zinc-300 mb-2">Pending invites</h4>
          {pending.length === 0 ? (
            <p className="text-xs text-zinc-400">No pending invites.</p>
          ) : (
            <ul className="space-y-1">
              {pending.map((inv) => {
                const remaining = Math.floor(inv.expires_ts) - now;
                return (
                  <li
                    key={inv.invite_id}
                    className="flex flex-col gap-1 text-xs bg-zinc-900/60 border border-zinc-800 rounded px-2 py-2 md:flex-row md:items-center md:justify-between md:gap-2"
                  >
                    <div className="min-w-0">
                      <span className="font-mono">{inv.invite_id}</span>
                      <span className="text-zinc-400 ml-2">{inv.scopes.map(scopeLabel).join(", ")}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="tabular-nums text-zinc-400" title="Time until expiry">
                        {formatCountdown(remaining)}
                      </span>
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] uppercase tracking-wide ${statusChipClass(inv.status)}`}
                      >
                        {statusChipLabel(inv.status, inv.redeemed_by ?? null)}
                      </span>
                      <button
                        type="button"
                        onClick={() => onRevoke(inv.invite_id)}
                        className="text-xs text-red-400 hover:underline"
                        aria-label={`Revoke ${inv.invite_id}`}
                      >
                        Revoke
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </form>
    </div>,
    document.body,
  );
}
