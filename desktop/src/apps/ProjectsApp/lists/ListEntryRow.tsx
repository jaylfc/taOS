import type { ProjectListEntry } from "@/lib/projects";
import { useMenu } from "@/components/look";

const STATUS_STYLE: Record<string, string> = {
  new: "bg-shell-surface-active text-(--color-shell-hue-blue)",
  seen: "bg-shell-surface-active text-shell-text/70",
  actioned: "bg-shell-surface-active text-(--color-shell-hue-green)",
  discuss: "bg-shell-surface-active text-(--color-shell-hue-orange)",
};

export function ListEntryRow({ entry, showOriginal, onShowOriginal, onToggleDone, onStatus, onDelete }: {
  entry: ProjectListEntry;
  showOriginal: boolean;
  onShowOriginal: () => void;
  onToggleDone: () => void;
  onStatus: (status: string) => void;
  onDelete: () => void;
}) {
  const tidied = entry.text !== entry.original_text;
  const menu = useMenu(() => [
    { label: entry.done ? "Mark as not done" : "Mark as done", action: onToggleDone },
    ...["new", "seen", "actioned", "discuss"].filter((v) => v !== entry.status).map((v) => ({ label: `Set to ${v}`, action: () => onStatus(v) })),
    { label: "Delete", action: onDelete },
  ]);
  return (
                      <li
                        {...menu.bind}
                        className="flex flex-col gap-1.5 rounded-[20px] bg-shell-surface px-[18px] py-3"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <label className="flex items-center gap-1.5 text-xs text-shell-text/70 max-md:min-h-11">
                            <input
                              type="checkbox"
                              checked={!!entry.done}
                              onChange={onToggleDone}
                              aria-label={`Mark ${entry.text} as done`}
                              className="size-4 accent-[var(--color-accent)] max-md:size-5"
                            />
                            Done
                          </label>
                          {entry.category && (
                            <span className="inline-flex items-center rounded-full bg-shell-border px-2 py-0.5 text-xs font-medium text-shell-text/70">
                              {entry.category}
                            </span>
                          )}
                          <span
                            className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium capitalize ${STATUS_STYLE[entry.status] ?? "bg-shell-border text-shell-text/70"}`}
                          >
                            {entry.status}
                          </span>
                          {tidied && (
                            <span className="relative inline-flex">
                              <button
                                type="button"
                                className="inline-flex items-center gap-1 text-xs text-shell-text/70 hover:text-shell-text"
                                title={entry.original_text}
                                onClick={onShowOriginal}
                                aria-label={`View original text for ${entry.text}`}
                              >
                                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                                  <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                                  <circle cx="12" cy="12" r="3" />
                                </svg>
                                original
                              </button>
                              {showOriginal && (
                                <div className="absolute left-0 top-full mt-1 z-50 text-xs text-shell-text bg-shell-bg-deep border border-shell-border rounded-lg p-2.5 shadow-lg whitespace-pre-wrap max-w-[280px]" role="tooltip">
                                  {entry.original_text}
                                </div>
                              )}
                            </span>
                          )}
                          <div className="ml-auto flex gap-2 text-xs">
                            <select
                              value={entry.status}
                              onChange={(e) => onStatus(e.target.value)}
                              aria-label={`Change status for ${entry.text}`}
                              className="h-8 rounded-full bg-shell-surface-active px-2 text-xs text-shell-text max-md:h-11"
                            >
                              <option value="new">new</option>
                              <option value="seen">seen</option>
                              <option value="actioned">actioned</option>
                              <option value="discuss">discuss</option>
                            </select>
                            <button
                              type="button"
                              onClick={onDelete}
                              aria-label={`Delete entry ${entry.text}`}
                              className="min-h-8 rounded-full px-2 font-semibold text-shell-danger max-md:min-h-11"
                            >
                              Delete
                            </button>
                          </div>
                        </div>
                        <p className={`text-sm ${entry.done ? "line-through text-shell-text/70" : "text-shell-text"}`}>
                          {entry.text}
                        </p>
                        {menu.node}
                      </li>
  );
}
