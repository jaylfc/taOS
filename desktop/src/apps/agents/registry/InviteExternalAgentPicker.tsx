import { FIELD } from "../look";
import { useState, useEffect } from "react";
import { Dialog, PillButton } from "@/components/look";
import { projectsApi } from "@/lib/projects";
import { copyText } from "@/lib/clipboard";

/** OS-level (project-less) mint result: the redeemable URL + PIN. */
interface OsInviteResult {
  invite_id: string;
  pin: string;
}

function osInviteUrl(inviteId: string): string {
  return `${window.location.origin}/i/${inviteId}`;
}

export function InviteExternalAgentPicker({
  onCancel,
  onPick,
}: {
  onCancel: () => void;
  onPick: (projectId: string) => void;
}) {
  const [projects, setProjects] = useState<import("@/lib/projects").Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [alias, setAlias] = useState("");
  // "" is the default "None" option: available in chat, assign to projects later.
  const [selected, setSelected] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<OsInviteResult | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setErr(null);
    projectsApi
      .list()
      .then((rows) => {
        if (!active) return;
        const list: import("@/lib/projects").Project[] = Array.isArray(rows) ? rows : [];
        setProjects(list);
      })
      .catch((e: unknown) => {
        if (active) setErr(e instanceof Error ? e.message : "Failed to load projects");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  // What was copied last, to say so on its button and aloud.
  const [copied, setCopied] = useState<string | null>(null);
  const [copyFailed, setCopyFailed] = useState(false);
  const copy = async (what: string, text: string) => {
    const ok = await copyText(text);
    setCopied(ok ? what : null);
    setCopyFailed(!ok);
  };
  const copyButton = (what: string, label: string, text: string) => (
    <PillButton className="shrink-0" accessibleName={label} onClick={() => void copy(what, text)}>
      {copied === what ? "Copied" : "Copy"}
    </PillButton>
  );

  const mintOsInvite = async () => {
    setSubmitting(true);
    setErr(null);
    try {
      const r = await fetch("/api/agents/invites", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scopes: ["a2a_send", "a2a_receive"],
          approval_mode: "auto",
          check_interval_secs: 1800,
          display_name: alias.trim() || null,
        }),
      });
      if (!r.ok) {
        const body = await r.json().catch(() => null);
        const why = [body?.error, body?.detail].find((v) => typeof v === "string" && v);
        setErr(`The invite could not be created: ${why ?? `the controller answered ${r.status}`}.`);
        return;
      }
      const data = (await r.json()) as OsInviteResult;
      setResult(data);
    } catch (e) {
      setErr("The invite could not be created: the controller could not be reached.");
    } finally {
      setSubmitting(false);
    }
  };

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    if (selected) {
      // A project was chosen: chain to the existing project-scoped mint UI.
      onPick(selected);
      return;
    }
    void mintOsInvite();
  };

  const instruction = result
    ? `Fetch ${osInviteUrl(result.invite_id)} and redeem with PIN ${result.pin}; follow the returned JSON instructions to join taOS as an external agent.`
    : "";

  return (
    <Dialog title="Invite external agent" label="Invite external agent" onClose={onCancel} className="w-[32rem]">
      {result ? (
        <section
          className="space-y-3"
          aria-label="Invite result"
        >
          <div className="space-y-1">
            <div className="text-xs text-shell-text/70">Invite URL</div>
            <div className="flex items-center gap-2">
              <code className="text-sm break-all bg-shell-surface-active rounded px-2 py-1 flex-1">
                {osInviteUrl(result.invite_id)}
              </code>
              {copyButton("URL", "Copy invite URL", osInviteUrl(result.invite_id))}
            </div>
          </div>
          <div className="space-y-1">
            <div className="text-xs text-shell-text/70">PIN (shown once)</div>
            <div className="flex items-center gap-2">
              <div className="text-4xl font-bold tracking-widest tabular-nums">{result.pin}</div>
              {copyButton("PIN", "Copy PIN", result.pin)}
            </div>
          </div>
          <div className="space-y-1">
            <div className="text-xs text-shell-text/70">Agent instruction</div>
            <div className="flex items-start gap-2">
              <code className="text-xs break-all bg-shell-surface-active rounded px-2 py-1 flex-1">{instruction}</code>
              {copyButton("Instruction", "Copy instruction", instruction)}
            </div>
          </div>
          <p className="text-xs text-shell-text/70">
            This agent has no project yet. Assign it to projects later from its
            row in the registry.
          </p>
          <p role="status" className={copyFailed ? "m-0 text-xs" : "sr-only"}>
            {copyFailed ? "Could not copy. Select the text and copy it yourself." : copied ? `${copied} copied` : ""}
          </p>
          <PillButton variant="primary" onClick={onCancel}>Done</PillButton>
        </section>
      ) : (
        <form
          onSubmit={onSubmit}
          className="space-y-3"
        >
          <label className="block text-sm">
            <span className="text-shell-text/70">Name / alias</span>
            <input
              type="text"
              value={alias}
              onChange={(e) => setAlias(e.target.value)}
              placeholder="e.g. Scout"
              className={`${FIELD} mt-1`}
              aria-label="Agent name or alias"
            />
          </label>
          {loading ? (
            <div className="text-xs text-shell-text/70">Loading projects…</div>
          ) : (
            <label className="block text-sm">
              <span className="text-shell-text/70">Project</span>
              <select
                value={selected}
                onChange={(e) => setSelected(e.target.value)}
                className={`${FIELD} mt-1`}
                aria-label="Project to invite into"
              >
                <option value="">None, available in chat, assign to projects later</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name || p.slug}
                  </option>
                ))}
              </select>
            </label>
          )}
          {err && (
            <p role="alert" className="text-[var(--color-shell-hue-red)] text-xs">{err}</p>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <PillButton onClick={onCancel} disabled={submitting}>Cancel</PillButton>
            <PillButton type="submit" variant="primary" disabled={submitting}>
              {selected ? "Continue" : submitting ? "Creating…" : "Create invite"}
            </PillButton>
          </div>
        </form>
      )}
    </Dialog>
  );
}
