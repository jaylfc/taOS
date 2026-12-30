import { useCallback, useEffect, useState } from "react";
import { GroupCard } from "@/components/look";
import { getUsers, words } from "./api";
import { LoadProblem } from "./LoadProblem";
import { scopeLabel, type Attachment } from "./types";

export function MCPUsedByPanel({ serverId }: { serverId: string }) {
  const [users, setUsers] = useState<Pick<Attachment, "scope_kind" | "scope_id">[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    getUsers(serverId).then(setUsers, (e) => setError(words(e)));
  }, [serverId]);
  useEffect(load, [load]);

  if (error) return <LoadProblem words={error} onRetry={load} />;
  if (!users) return <p className="m-0 text-sm text-shell-text/70">Loading...</p>;
  return (
    <div className="mx-auto flex w-full max-w-[720px] flex-col gap-3">
      <p className="m-0 text-sm text-shell-text/70">Agents that may use this server. Groups are listed under Permissions.</p>
      {users.length === 0 ? (
        <p className="m-0 rounded-[20px] bg-shell-surface p-4 text-sm font-semibold">No agent may use this server yet</p>
      ) : (
        <GroupCard label="Agents that may use this server">
          {users.map((u, i) => (
            <span key={i} className="min-w-0 text-sm font-medium [overflow-wrap:anywhere]">{scopeLabel(u)}</span>
          ))}
        </GroupCard>
      )}
    </div>
  );
}
