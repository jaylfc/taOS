import { useState } from "react";
import { Bot, Plus, User } from "lucide-react";
import { Dialog, GroupCard, PillButton } from "@/components/look";
import { removeMember, words } from "./api";
import { ShareDialog } from "./ShareDialog";
import { ACTIONS, permissionLabel, type NoteDetail, type NoteMember } from "./types";

export function ShareTab({ doc, onChanged }: { doc: NoteDetail; onChanged: () => void }) {
  const [adding, setAdding] = useState(false);
  const [leaving, setLeaving] = useState<NoteMember | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const owner = doc.access === "owner";

  async function remove(m: NoteMember) {
    setBusy(true);
    setError(null);
    try {
      await removeMember(doc.id, m);
      setLeaving(null);
      onChanged();
    } catch (e) {
      setError(words(e));
    }
    setBusy(false);
  }

  return (
    <>
      <div className="flex items-center justify-between gap-3">
        <p className="m-0 text-sm text-shell-text/70">
          {doc.members.length === 0 ? "Only the owner can see this note." : owner ? "These people and agents can use this note." : "Only the owner can change who has access."}
        </p>
        {owner && <PillButton icon={Plus} variant="primary" onClick={() => setAdding(true)}>Share</PillButton>}
      </div>
      {doc.members.length > 0 && (
        <GroupCard label="Shared with">
          {doc.members.map((m) => {
            const Icon = m.type === "agent" ? Bot : User;
            return (
              <div key={`${m.type}:${m.id}`} className="flex w-full items-center gap-3">
                <Icon aria-hidden="true" size={19} className="shrink-0 text-shell-text/70" />
                <div className="min-w-0 flex-1">
                  <p className="m-0 text-sm font-semibold text-shell-text [overflow-wrap:anywhere]">{m.name}</p>
                  <p className="m-0 text-[13px] text-shell-text/70">
                    {[m.type === "agent" ? "Agent" : "Person", permissionLabel(m.permission), ACTIONS.find((a) => a.id === m.action)?.label].filter(Boolean).join(", ")}
                  </p>
                  {m.instruction && <p className="m-0 mt-0.5 text-[13px] text-shell-text/70 [overflow-wrap:anywhere]">{m.instruction}</p>}
                </div>
                {owner && <PillButton danger accessibleName={`Remove ${m.name}`} onClick={() => { setError(null); setLeaving(m); }}>Remove</PillButton>}
              </div>
            );
          })}
        </GroupCard>
      )}
      {adding && <ShareDialog docId={doc.id} members={doc.members} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); onChanged(); }} />}
      {leaving && (
        <Dialog title={`Remove ${leaving.name}?`} onClose={() => setLeaving(null)} busy={busy} actions={
          <>
            <PillButton onClick={() => setLeaving(null)} disabled={busy}>Cancel</PillButton>
            <PillButton variant="primary" onClick={() => void remove(leaving)} disabled={busy}>{busy ? "Removing..." : "Remove"}</PillButton>
          </>
        }>
          <p className="m-0 text-sm text-shell-text/80">{leaving.name} can no longer open this note. Entries already written stay.</p>
          {error && <p role="alert" className="m-0 text-sm text-shell-danger">{error}</p>}
        </Dialog>
      )}
    </>
  );
}
