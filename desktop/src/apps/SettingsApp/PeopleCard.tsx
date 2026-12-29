import { useEffect, useState } from "react";
import { Copy, KeyRound, Plus, Trash2 } from "lucide-react";
import { Avatar, PillButton, RoundButton } from "@/components/look";
import { copyText } from "@/lib/clipboard";
import { Group, Loading, Nothing, Problem, Row, Spot } from "./parts";
import { DeleteUserModal, ResetPasswordModal } from "./UserAccessDialogs";
import { AddUserModal, CopyButton } from "./UserDialogs";
import { isObject, useRead } from "./use-read";

export interface UserRecord {
  id: string;
  username: string;
  full_name: string;
  email: string;
  is_admin: boolean;
  pending: boolean;
  invite_code?: string;
  last_login_at?: number | null;
}

/** Everybody with an account here. Only an administrator sees it. */
export function PeopleCard({ me, multiUser, stamp }: {
  me: string;
  multiUser: boolean;
  /** Goes up when a person was changed elsewhere on the page. */
  stamp: number;
}) {
  const { data: users, failed, busy, reload } = useRead("/auth/users", (b) =>
    isObject(b) && Array.isArray(b.users) ? (b.users as UserRecord[]) : null);
  const [adding, setAdding] = useState(false);
  const [resetTarget, setResetTarget] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
  useEffect(() => { if (stamp) void reload(); }, [stamp, reload]);

  return (
    <Spot id="users.people">
      {failed && <Problem role="status" onRetry={reload}>Could not read who has an account here.</Problem>}
      {!users && busy && <Loading />}
      <Group title="People" lead={multiUser ? "With several people, a new sign-in does not stay signed in unless they ask for it." : undefined}
        action={<PillButton icon={Plus} onClick={() => setAdding(true)}>Add user</PillButton>}>
        {users?.length === 0 && <Nothing>No users yet.</Nothing>}
        {users?.map((u) => {
          const other = u.username !== me;
          return (
            <Row
              key={u.username}
              icon={<Avatar id={u.username} name={u.full_name || u.username} size={38} person />}
              title={u.username}
              hint={(
                <>
                  <span className="block">{[u.full_name, u.email, u.is_admin ? "Admin" : ""].filter(Boolean).join(" · ") || "No name or email given"}</span>
                  {u.pending
                    ? <span className="block text-warning-text">Has not signed in yet{u.invite_code && <>, invite code <span className="select-text font-mono">{u.invite_code}</span></>}</span>
                    : <span className="block">{u.last_login_at ? `Last sign-in ${new Date(u.last_login_at * 1000).toLocaleDateString()}` : "Last sign-in not known"}</span>}
                </>
              )}
              menu={() => [
                ...(other ? [{ label: "Reset password", icon: <KeyRound size={14} />, action: () => setResetTarget(u.username) }] : []),
                ...(u.invite_code ? [{ label: "Copy invite code", icon: <Copy size={14} />, action: () => void copyText(u.invite_code!) }] : []),
                ...(other ? [{ label: "Remove", icon: <Trash2 size={14} />, action: () => setDeleteTarget(u.username) }] : []),
              ]}
            >
              {u.pending && u.invite_code && <CopyButton text={u.invite_code} label={`Copy invite code for ${u.username}`} />}
              {other && (
                <>
                  <RoundButton icon={KeyRound} label={`Reset password for ${u.username}`} onClick={() => setResetTarget(u.username)} />
                  <RoundButton icon={Trash2} label={`Remove ${u.username}`} onClick={() => setDeleteTarget(u.username)} />
                </>
              )}
            </Row>
          );
        })}
      </Group>
      {adding && <AddUserModal onClose={() => setAdding(false)} onAdded={() => void reload()} />}
      {resetTarget && <ResetPasswordModal username={resetTarget} onClose={() => setResetTarget(null)} onReset={() => void reload()} />}
      {deleteTarget && <DeleteUserModal username={deleteTarget} onClose={() => setDeleteTarget(null)} onDeleted={() => void reload()} />}
    </Spot>
  );
}
