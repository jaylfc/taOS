import type { Routine } from "@/lib/projects";

function relativeTime(ts: number | null): string {
  if (!ts) return "never";
  const diff = Math.max(0, Date.now() - ts * 1000);
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

function untilTime(ts: number | null): string {
  if (!ts) return "—";
  const diff = ts * 1000 - Date.now();
  if (diff <= 0) return "due now";
  const mins = Math.round(diff / 60_000);
  if (mins < 60) return `in ${mins}m`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `in ${hrs}h`;
  return `in ${Math.round(hrs / 24)}d`;
}

export function RoutineRow({ routine: r, onToggle, onRun, onDelete }: {
  routine: Routine;
  onToggle: () => void;
  onRun: () => void;
  onDelete: () => void;
}) {
            const webhookUrl =
              r.trigger_kind === "webhook" && r.webhook_token
                ? `${window.location.origin}/api/webhooks/routines/${r.webhook_token}`
                : null;
            return (
              <li
                className="flex flex-col gap-1.5 rounded-xl border border-shell-border bg-shell-surface p-3.5"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center rounded-full bg-accent/10 px-2 py-0.5 text-xs font-medium capitalize text-accent">
                    {r.trigger_kind}
                  </span>
                  <p className="text-sm font-medium text-shell-text">{r.title}</p>
                  <label className="ml-auto flex items-center gap-1.5 text-xs text-shell-text-secondary">
                    <input
                      type="checkbox"
                      checked={!!r.enabled}
                      onChange={onToggle}
                      aria-label={`Toggle enabled for ${r.title}`}
                    />
                    Enabled
                  </label>
                </div>
                {r.trigger_kind === "cron" && (
                  <p className="text-xs text-shell-text-tertiary">
                    <code>{r.cron_expr}</code> · last fired {relativeTime(r.last_fired)} · next fire{" "}
                    {untilTime(r.next_fire)}
                  </p>
                )}
                {webhookUrl && (
                  <p className="truncate text-xs text-shell-text-tertiary" title={webhookUrl}>
                    {webhookUrl}
                  </p>
                )}
                {r.assignee_id && (
                  <p className="text-xs text-shell-text-tertiary">Assignee: {r.assignee_id}</p>
                )}
                <div className="flex justify-end gap-3 text-xs">
                  <button
                    type="button"
                    onClick={onRun}
                    className="text-accent hover:underline"
                  >
                    Run now
                  </button>
                  <button
                    type="button"
                    onClick={onDelete}
                    className="text-red-400 hover:underline"
                    aria-label={`Delete ${r.title}`}
                  >
                    Delete
                  </button>
                </div>
              </li>
            );
}
