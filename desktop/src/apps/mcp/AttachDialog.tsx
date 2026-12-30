import { useCallback, useEffect, useState } from "react";
import { Plus, X } from "lucide-react";
import { Dialog, PillButton, RoundButton, Segmented, Toggle } from "@/components/look";
import { cn } from "@/lib/utils";
import { addAttachment, getAgents, getGroups, getTools, words } from "./api";
import type { Attachment, Scope, Tool } from "./types";

type Kind = Attachment["scope_kind"];

const FIELD = "min-w-0 rounded-xl bg-shell-surface-active px-3 text-sm text-shell-text outline-none placeholder:text-shell-text/60 focus-visible:ring-2 focus-visible:ring-accent max-md:text-base";
const LEGEND = "text-[13px] font-semibold text-shell-text/70";

export function AttachDialog({ serverId, attachments, onSaved, onClose }: {
  serverId: string;
  attachments: Attachment[];
  onSaved: () => void;
  onClose: () => void;
}) {
  const [kind, setKind] = useState<Kind>("agent");
  const [scopes, setScopes] = useState<Record<"agent" | "group", Scope[] | null>>({ agent: null, group: null });
  const [scopeProblem, setScopeProblem] = useState<Record<"agent" | "group", string | null>>({ agent: null, group: null });
  const [search, setSearch] = useState("");
  const [scope, setScope] = useState<Scope | null>(null);
  const [allTools, setAllTools] = useState(true);
  const [tools, setTools] = useState<Tool[]>([]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [typedTools, setTypedTools] = useState("");
  const [patterns, setPatterns] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadScopes = useCallback((of: "agent" | "group") => {
    setScopeProblem((all) => ({ ...all, [of]: null }));
    (of === "agent" ? getAgents() : getGroups()).then(
      (list) => setScopes((all) => ({ ...all, [of]: list })),
      (e) => setScopeProblem((all) => ({ ...all, [of]: words(e) })),
    );
  }, []);

  useEffect(() => {
    let gone = false;
    loadScopes("agent");
    loadScopes("group");
    // no list of tools: their names can be typed
    getTools(serverId).then((t) => { if (!gone) setTools(t); }, () => {});
    return () => { gone = true; };
  }, [serverId, loadScopes]);

  const allowed = [...new Set([...chosen, ...typedTools.split(/[\s,]+/).filter(Boolean)])];
  const resources = patterns.map((p) => p.trim()).filter(Boolean);
  const who = kind === "all" ? "All agents" : scope?.label;
  const known = kind === "all" ? [] : scopes[kind];
  const shown = known?.filter((s) => s.label.toLowerCase().includes(search.trim().toLowerCase()));
  const listProblem = kind === "all" ? null : scopeProblem[kind];

  async function save() {
    if (!who) return setError(kind === "agent" ? "Choose an agent." : "Choose a group.");
    // an empty list means every tool to the controller: never send it by accident
    if (!allTools && allowed.length === 0) return setError("Name at least one tool, or allow all tools.");
    const id = kind === "all" ? null : scope!.id;
    if (attachments.some((a) => a.scope_kind === kind && (a.scope_id ?? null) === id)) {
      return setError(`${who} ${kind === "all" ? "have" : "has"} access already. Remove that entry first to change it.`);
    }
    setSaving(true);
    setError(null);
    try {
      await addAttachment(serverId, { scope_kind: kind, scope_id: id, allowed_tools: allTools ? [] : allowed, allowed_resources: resources });
      onSaved();
    } catch (e) {
      setError(words(e));
      setSaving(false);
    }
  }

  return (
    <Dialog title="Give access" onClose={onClose} busy={saving} actions={
      <>
        <PillButton onClick={onClose} disabled={saving}>Cancel</PillButton>
        <PillButton variant="primary" onClick={() => void save()} disabled={saving}>{saving ? "Saving..." : "Give access"}</PillButton>
      </>
    }>
      <Segmented label="Who gets access" value={kind}
        options={[{ id: "agent", label: "One agent" }, { id: "group", label: "One group" }, { id: "all", label: "All agents" }]}
        onPick={(k) => { setKind(k); setScope(null); setSearch(""); setError(null); }} />

      {kind !== "all" && (
        <div className="flex flex-col gap-2">
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search" aria-label={`Search ${kind}s`} className={cn(FIELD, "h-9 max-md:h-11")} />
          <div role="group" aria-label={kind === "agent" ? "Agents" : "Groups"} className="max-h-40 overflow-y-auto rounded-xl bg-shell-surface p-1">
            {listProblem ? (
              <div className="flex flex-col items-start gap-2 p-2">
                <p role="alert" className="m-0 text-[13px] text-shell-danger">{listProblem}</p>
                <PillButton onClick={() => loadScopes(kind)}>Try again</PillButton>
              </div>
            ) : !shown ? <p className="m-0 p-2 text-[13px] text-shell-text/70">Loading...</p>
              : shown.length === 0 ? <p className="m-0 p-2 text-[13px] text-shell-text/70">{known?.length ? "No match." : `There is no ${kind} yet.`}</p>
              : shown.map((s) => (
                <button key={s.id} type="button" aria-pressed={scope?.id === s.id} onClick={() => { setScope(s); setError(null); }}
                  className={cn("flex min-h-9 w-full items-center rounded-lg px-2.5 text-left text-sm text-shell-text outline-none [overflow-wrap:anywhere] focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent max-md:min-h-11",
                    scope?.id === s.id ? "bg-accent-soft font-semibold" : "hover:bg-shell-surface-hover")}>
                  {s.label}
                </button>
              ))}
          </div>
        </div>
      )}

      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-3">
          <span className={LEGEND}>Allow all tools</span>
          <Toggle label="Allow all tools" checked={allTools} onChange={(v) => { setAllTools(v); setError(null); }} />
        </div>
        {!allTools && tools.map((t) => (
          <label key={t.name} className="flex min-h-9 cursor-pointer items-start gap-2.5 text-sm max-md:min-h-11">
            <input type="checkbox" checked={chosen.includes(t.name)} className="mt-0.5 size-4 accent-[var(--color-accent)]"
              onChange={() => setChosen((c) => (c.includes(t.name) ? c.filter((x) => x !== t.name) : [...c, t.name]))} />
            <span className="min-w-0 [overflow-wrap:anywhere]">
              <span className="font-medium">{t.name}</span>
              {t.description && <span className="block text-[12px] text-shell-text/70">{t.description}</span>}
            </span>
          </label>
        ))}
        {!allTools && (
          <textarea value={typedTools} onChange={(e) => { setTypedTools(e.target.value); setError(null); }} rows={2} spellCheck={false} autoCapitalize="none"
            aria-label={tools.length ? "Other tool names" : "Tool names"} placeholder={tools.length ? "Other tool names" : "Tool names, one per line"} className={cn(FIELD, "resize-y py-2 font-mono")} />
        )}
      </div>

      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-3">
          <span className={LEGEND}>Resources</span>
          <PillButton icon={Plus} onClick={() => setPatterns((p) => [...p, ""])}>Add limit</PillButton>
        </div>
        {patterns.map((p, i) => (
          <div key={i} className="flex items-center gap-2">
            <input value={p} onChange={(e) => setPatterns((all) => all.map((v, k) => (k === i ? e.target.value : v)))} placeholder="/workspace/*" spellCheck={false}
              autoCapitalize="none" aria-label={`Resource limit ${i + 1}`} className={cn(FIELD, "h-9 flex-1 font-mono max-md:h-11")} />
            <RoundButton icon={X} label={`Remove resource limit ${i + 1}`} onClick={() => setPatterns((all) => all.filter((_, k) => k !== i))} />
          </div>
        ))}
      </div>

      <p className="m-0 rounded-xl bg-shell-surface px-3 py-2.5 text-[13px] text-shell-text/85 [overflow-wrap:anywhere]">
        {who ?? (kind === "agent" ? "The chosen agent" : "The chosen group")} may use{" "}
        {allTools ? "every tool" : allowed.length ? `only ${allowed.join(", ")}` : "no tool yet"}, with{" "}
        {resources.length ? `only the resources ${resources.join(", ")}` : "every resource"}.
      </p>
      {error && <p role="alert" className="m-0 text-sm text-shell-danger">{error}</p>}
    </Dialog>
  );
}
