import { formatCountdown, statusChipClass, statusChipLabel, type PendingInvite } from "../PendingInvites";
import { scopeLabel } from "./presets";

export function InvitePending({ pending, now, onRevoke }: {
  pending: PendingInvite[];
  now: number;
  onRevoke: (inviteId: string) => void;
}) {
  return (
        <section className="border-t border-shell-border pt-3" aria-label="Pending invites">
          <h4 className="text-sm font-medium text-shell-text mb-2">Pending invites</h4>
          {pending.length === 0 ? (
            <p className="text-xs text-shell-text/70">No pending invites.</p>
          ) : (
            <ul className="space-y-1">
              {pending.map((inv) => {
                const remaining = Math.floor(inv.expires_ts) - now;
                return (
                  <li
                    key={inv.invite_id}
                    className="flex flex-col gap-1 text-xs bg-shell-surface rounded-2xl px-3 py-2 md:flex-row md:items-center md:justify-between md:gap-2"
                  >
                    <div className="min-w-0">
                      <span className="font-mono">{inv.invite_id}</span>
                      <span className="text-shell-text/70 ml-2">{inv.scopes.map(scopeLabel).join(", ")}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="tabular-nums text-shell-text/70" title="Time until expiry">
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
                        className="text-xs text-shell-danger hover:underline"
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
  );
}
