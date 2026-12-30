import { useEffect, useState } from "react";
import { Dialog, PillButton, Segmented } from "@/components/look";
import { cn } from "@/lib/utils";
import { addMember, getAgents, words } from "./api";
import { FIELD, LEGEND } from "./styles";
import { ACTIONS, PERMISSIONS, type AgentAction, type NoteMember, type Permission } from "./types";

export function ShareDialog({ docId, members, onSaved, onClose }: {
  docId: string;
  members: NoteMember[];
  onSaved: () => void;
  onClose: () => void;
}) {
  const [type, setType] = useState<NoteMember["type"]>("user");
  const [person, setPerson] = useState("");
  const [agents, setAgents] = useState<{ id: string; label: string }[] | null>(null);
  const [agent, setAgent] = useState<string | null>(null);
  const [permission, setPermission] = useState<Permission>("viewer");
  const [action, setAction] = useState<AgentAction | null>(null);
  const [instruction, setInstruction] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (type !== "agent" || agents) return;
    let gone = false;
    getAgents().then((a) => { if (!gone) setAgents(a); }, (e) => { if (!gone) setError(words(e)); });
    return () => { gone = true; };
  }, [type, agents]);

  // who has access already keeps their entry; it can be taken away and given again
  const free = agents?.filter((a) => !members.some((m) => m.type === "agent" && m.id === a.id));
  const id = type === "agent" ? agent : person.trim();

  async function save() {
    if (saving || !id) return;
    setSaving(true);
    setError(null);
    try {
      await addMember(docId, { type, id, permission, action: type === "agent" ? action : null, instruction: type === "agent" ? instruction.trim() : "" });
      onSaved();
    } catch (e) {
      setError(words(e));
      setSaving(false);
    }
  }

  return (
    <Dialog title="Share note" onClose={onClose} busy={saving} actions={
      <>
        <PillButton onClick={onClose} disabled={saving}>Cancel</PillButton>
        <PillButton variant="primary" onClick={() => void save()} disabled={saving || !id}>{saving ? "Sharing..." : "Share"}</PillButton>
      </>
    }>
      <Segmented label="Share with" value={type} options={[{ id: "user", label: "A person" }, { id: "agent", label: "An agent" }]}
        onPick={(t) => { setType(t); setError(null); }} disabled={saving} />
      {type === "user" ? (
        <label className="flex flex-col gap-1.5">
          <span className={LEGEND}>Username or email</span>
          <input value={person} onChange={(e) => { setPerson(e.target.value); setError(null); }} autoCapitalize="none" spellCheck={false} autoComplete="off"
            disabled={saving}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void save(); } }} className={cn(FIELD, "h-9 max-md:h-11")} />
        </label>
      ) : (
        <div role="group" aria-label="Agents" className="max-h-40 shrink-0 overflow-y-auto rounded-xl bg-shell-surface p-1">
          {!free ? <p className="m-0 p-2 text-[13px] text-shell-text/70">{error ? "The agents could not be loaded." : "Loading..."}</p>
            : free.length === 0 ? <p className="m-0 p-2 text-[13px] text-shell-text/70">{agents?.length ? "Every agent has access already." : "There is no agent yet."}</p>
            : free.map((a) => (
              <button key={a.id} type="button" aria-pressed={agent === a.id} disabled={saving} onClick={() => { setAgent(a.id); setError(null); }}
                className={cn("flex min-h-9 w-full items-center rounded-lg px-2.5 text-left text-sm text-shell-text outline-none [overflow-wrap:anywhere] focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent max-md:min-h-11",
                  agent === a.id ? "bg-accent-soft font-semibold" : "hover:bg-shell-surface-hover")}>
                {a.label}
              </button>
            ))}
        </div>
      )}
      <div className="flex flex-col gap-1.5">
        <span className={LEGEND}>Rights</span>
        <Segmented label="Rights" options={PERMISSIONS} value={permission} onPick={setPermission} disabled={saving} />
        <p className="m-0 text-[13px] text-shell-text/70">A {permission} {PERMISSIONS.find((p) => p.id === permission)!.hint}.</p>
      </div>
      {type === "agent" && (
        <>
          <div className="flex flex-col gap-1.5">
            <span className={LEGEND}>When an entry is added (optional)</span>
            <div role="group" aria-label="When an entry is added" className="flex flex-wrap gap-1.5">
              {ACTIONS.map((a) => (
                <button key={a.id} type="button" aria-pressed={action === a.id} disabled={saving} onClick={() => setAction(action === a.id ? null : a.id)}
                  className={cn("h-9 rounded-full px-3.5 text-[13px] font-semibold outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:h-11",
                    action === a.id ? "bg-accent-soft text-shell-text ring-1 ring-accent" : "bg-shell-surface-active text-shell-text/80 hover:text-shell-text")}>
                  {a.label}
                </button>
              ))}
            </div>
          </div>
          <label className="flex flex-col gap-1.5">
            <span className={LEGEND}>What the agent should do (optional)</span>
            <textarea value={instruction} onChange={(e) => setInstruction(e.target.value)} rows={2} maxLength={4000} disabled={saving} className={cn(FIELD, "resize-y py-2")} />
          </label>
        </>
      )}
      {error && <p role="alert" className="m-0 text-sm text-shell-danger">{error}</p>}
    </Dialog>
  );
}
