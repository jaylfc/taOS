import { useState } from "react";
import { Plus } from "lucide-react";
import { GroupCard, PillButton } from "@/components/look";
import { removeAttachment, words } from "./api";
import { AttachDialog } from "./AttachDialog";
import { LoadProblem } from "./LoadProblem";
import { scopeLabel, type Attachment } from "./types";

function Limits({ title, names, none }: { title: string; names: string[]; none: string }) {
  if (names.length === 0) return <p className="m-0 text-[13px] text-shell-text/70">{none}</p>;
  return (
    <p className="m-0 text-[13px] text-shell-text/70 [overflow-wrap:anywhere]">
      {title}:{" "}
      {names.map((n, i) => <span key={n}>{i > 0 && ", "}<span className="font-mono text-shell-text">{n}</span></span>)}
    </p>
  );
}

export function MCPPermissionsPanel({ serverId, attachments, problem, onReload }: {
  serverId: string;
  attachments: Attachment[] | null;
  problem: string | null;
  onReload: () => void;
}) {
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (problem) return <LoadProblem words={problem} onRetry={onReload} />;
  if (!attachments) return <p className="m-0 text-sm text-shell-text/70">Loading...</p>;

  async function remove(id: number) {
    setRemoving(id);
    setError(null);
    try {
      await removeAttachment(serverId, id);
      onReload();
    } catch (e) {
      setError(words(e));
    }
    setRemoving(null);
  }

  return (
    <div className="mx-auto flex w-full max-w-[720px] flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="m-0 min-w-0 flex-1 text-sm text-shell-text/70">Only the agents and groups listed here may use this server.</p>
        <PillButton icon={Plus} onClick={() => setAdding(true)}>Give access</PillButton>
      </div>
      {error && <p role="alert" className="m-0 text-sm text-shell-danger">{error}</p>}
      {attachments.length === 0 ? (
        <p className="m-0 rounded-[20px] bg-shell-surface p-4 text-sm font-semibold">No agent may use this server yet</p>
      ) : (
        <GroupCard label="Who has access">
          {attachments.map((a) => (
            <div key={a.id} className="flex w-full min-w-0 items-center justify-between gap-3">
              <div className="flex min-w-0 flex-col gap-0.5">
                <p className="m-0 text-sm font-semibold [overflow-wrap:anywhere]">{scopeLabel(a)}</p>
                <Limits title="Tools" names={a.allowed_tools} none="Every tool" />
                <Limits title="Resources" names={a.allowed_resources} none="Every resource" />
              </div>
              <PillButton danger disabled={removing !== null} accessibleName={`Remove access of ${scopeLabel(a)}`} onClick={() => void remove(a.id)}>Remove</PillButton>
            </div>
          ))}
        </GroupCard>
      )}
      {adding && (
        <AttachDialog serverId={serverId} attachments={attachments} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); onReload(); }} />
      )}
    </div>
  );
}
