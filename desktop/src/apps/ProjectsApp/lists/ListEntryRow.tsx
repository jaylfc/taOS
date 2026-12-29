import type { ProjectListEntry } from "@/lib/projects";

const STATUS_STYLE: Record<string, string> = {
  new: "bg-blue-500/15 text-blue-400",
  seen: "bg-shell-bg-deep text-shell-text-tertiary",
  actioned: "bg-green-500/15 text-green-400",
  discuss: "bg-amber-500/15 text-amber-400",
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
  return (
                      <li
                        className="flex flex-col gap-1.5 rounded-xl border border-shell-border bg-shell-surface p-3.5"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <label className="flex items-center gap-1.5 text-xs text-shell-text-secondary">
                            <input
                              type="checkbox"
                              checked={!!entry.done}
                              onChange={onToggleDone}
                              aria-label={`Mark ${entry.text} as done`}
                              className="rounded border-shell-border"
                            />
                            Done
                          </label>
                          {entry.category && (
                            <span className="inline-flex items-center rounded-full bg-shell-border px-2 py-0.5 text-xs font-medium text-shell-text-secondary">
                              {entry.category}
                            </span>
                          )}
                          <span
                            className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium capitalize ${STATUS_STYLE[entry.status] ?? "bg-shell-border text-shell-text-secondary"}`}
                          >
                            {entry.status}
                          </span>
                          {tidied && (
                            <span className="relative inline-flex">
                              <button
                                type="button"
                                className="inline-flex items-center gap-1 text-xs text-shell-text-tertiary hover:text-shell-text"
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
                              className="rounded bg-shell-bg-deep px-1.5 py-0.5 text-xs text-shell-text border border-shell-border"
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
                              className="text-red-400 hover:underline"
                            >
                              Delete
                            </button>
                          </div>
                        </div>
                        <p className={`text-sm ${entry.done ? "line-through text-shell-text-tertiary" : "text-shell-text"}`}>
                          {entry.text}
                        </p>
                      </li>
  );
}
