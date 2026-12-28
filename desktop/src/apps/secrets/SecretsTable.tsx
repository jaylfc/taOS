import { Fragment } from "react";
import { Eye, EyeOff, Trash2, Edit, History } from "lucide-react";
import { Button } from "@/components/ui";
import type { Secret } from "../SecretsApp";
import type { AuditEntryView } from "./SecretsMobileList";

export function SecretsTable({
  secrets,
  categoryStyles,
  auditOpenFor,
  auditLoading,
  auditErrors,
  auditFor,
  deletingName,
  onToggleAudit,
  onRetryAudit,
  onReveal,
  onEdit,
  onDelete,
}: {
  secrets: Secret[];
  categoryStyles: Record<string, string>;
  auditOpenFor: string | null;
  auditLoading: string | null;
  auditErrors: ReadonlySet<string>;
  auditFor: (name: string) => AuditEntryView[];
  deletingName: string | null;
  onToggleAudit: (secret: Secret) => void;
  onRetryAudit: (secret: Secret) => void;
  onReveal: (name: string) => void;
  onEdit: (secret: Secret) => void;
  onDelete: (name: string) => void;
}) {
  return (
    <div className="overflow-x-auto -mx-4 md:mx-0">
      <table className="w-full text-left min-w-[720px]" aria-label="Secrets table">
        <thead>
          <tr className="border-b border-white/5 text-[11px] uppercase tracking-wider text-shell-text-tertiary">
            <th className="px-4 py-2.5 font-medium">Name</th>
            <th className="px-4 py-2.5 font-medium">Category</th>
            <th className="px-4 py-2.5 font-medium">Value</th>
            <th className="px-4 py-2.5 font-medium">Description</th>
            <th className="px-4 py-2.5 font-medium">Agent Access</th>
            <th className="px-4 py-2.5 font-medium">Actions</th>
          </tr>
        </thead>
        <tbody>
          {secrets.map((secret) => (
            <Fragment key={secret.name}>
              <tr className="border-b border-white/5 hover:bg-shell-surface/50 transition-colors">
                <td className="px-4 py-3">
                  <span className="font-medium text-sm font-mono">{secret.name}</span>
                </td>
                <td className="px-4 py-3">
                  <span
                    className={`inline-block px-2 py-0.5 rounded-full text-[10px] font-medium ${
                      categoryStyles[secret.category] ?? "bg-white/5 text-shell-text-tertiary"
                    }`}
                  >
                    {secret.category}
                  </span>
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-1.5">
                    <span className="text-sm font-mono text-shell-text-secondary max-w-[180px] truncate">
                      {secret.value}
                    </span>
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => onReveal(secret.name)}
                      className="h-7 w-7"
                      aria-label={secret.revealed ? `Hide ${secret.name}` : `Reveal ${secret.name}`}
                      title={secret.revealed ? "Hide" : "Reveal"}
                    >
                      {secret.revealed ? <EyeOff size={13} /> : <Eye size={13} />}
                    </Button>
                  </div>
                </td>
                <td className="px-4 py-3 text-sm text-shell-text-secondary max-w-[200px] truncate">
                  {secret.description || <span className="text-shell-text-tertiary">--</span>}
                </td>
                <td className="px-4 py-3">
                  <div className="flex flex-wrap gap-1">
                    {secret.agents.length === 0 ? (
                      <span className="text-xs text-shell-text-tertiary">None</span>
                    ) : (
                      secret.agents.map((agent) => (
                        <span
                          key={agent}
                          className="px-1.5 py-0.5 rounded bg-white/5 text-[10px] text-shell-text-secondary"
                        >
                          {agent}
                        </span>
                      ))
                    )}
                  </div>
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-1">
                    {secret.id > 0 && (
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => onToggleAudit(secret)}
                        className="h-7 w-7"
                        aria-label={`Access log for ${secret.name}`}
                        aria-expanded={auditOpenFor === secret.name}
                        title="Access log"
                      >
                        <History size={14} />
                      </Button>
                    )}
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => onEdit(secret)}
                      className="h-7 w-7"
                      aria-label={`Edit ${secret.name}`}
                      title="Edit"
                    >
                      <Edit size={14} />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => onDelete(secret.name)}
                      disabled={deletingName === secret.name}
                      className="h-7 w-7 hover:text-red-400 hover:bg-red-500/15"
                      aria-label={`Delete ${secret.name}`}
                      title="Delete"
                    >
                      <Trash2 size={14} />
                    </Button>
                  </div>
                </td>
              </tr>
              {auditOpenFor === secret.name && (
                <tr className="border-b border-white/5 bg-shell-bg-deep/60">
                  <td colSpan={6} className="px-4 py-3">
                    <p className="text-[11px] uppercase tracking-wider text-shell-text-tertiary mb-2">
                      Access log -- every recorded read of this secret
                    </p>
                    {auditLoading === secret.name ? (
                      <p className="text-sm text-shell-text-tertiary">Loading access log...</p>
                    ) : auditErrors.has(secret.name) ? (
                      <p className="text-sm text-shell-text-tertiary">
                        Could not load the access log.{" "}
                        <button
                          type="button"
                          className="underline text-shell-text-secondary"
                          onClick={() => onRetryAudit(secret)}
                        >
                          Retry
                        </button>
                      </p>
                    ) : auditFor(secret.name).length === 0 ? (
                      <p className="text-sm text-shell-text-tertiary">No reads recorded yet.</p>
                    ) : (
                      <ul className="space-y-1">
                        {auditFor(secret.name).map((entry) => (
                          <li
                            key={entry.id}
                            className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-sm"
                          >
                            <span className="font-mono text-shell-text-secondary">
                              {new Date(entry.read_at * 1000).toLocaleString()}
                            </span>
                            <span className="text-shell-text">
                              {entry.agent_name ?? "owner"}
                            </span>
                            <span className="px-1.5 py-0.5 rounded bg-white/5 text-[10px] text-shell-text-secondary">
                              {entry.source}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}
