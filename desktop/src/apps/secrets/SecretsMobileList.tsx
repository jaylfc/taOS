import { Eye, EyeOff, Trash2, Edit, History } from "lucide-react";
import { Button, Card, CardContent } from "@/components/ui";
import type { Secret } from "../SecretsApp";

export interface AuditEntryView {
  id: number;
  secret_id: number;
  agent_name: string | null;
  read_at: number;
  source: string;
}

export function SecretsMobileList({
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
    <div className="px-4 pb-4 space-y-2.5" aria-label="Secrets list">
      {secrets.map((secret) => (
        <Card key={secret.name} className="bg-shell-surface border-white/5">
          <CardContent className="p-3.5 space-y-2.5">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="font-medium text-sm font-mono truncate">{secret.name}</p>
                <span
                  className={`inline-block mt-1 px-2 py-0.5 rounded-full text-[10px] font-medium ${
                    categoryStyles[secret.category] ?? "bg-white/5 text-shell-text-tertiary"
                  }`}
                >
                  {secret.category}
                </span>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                {secret.id > 0 && (
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => onToggleAudit(secret)}
                    className="h-11 w-11"
                    aria-label={`Access log for ${secret.name}`}
                    aria-expanded={auditOpenFor === secret.name}
                    title="Access log"
                  >
                    <History size={16} />
                  </Button>
                )}
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => onEdit(secret)}
                  className="h-11 w-11"
                  aria-label={`Edit ${secret.name}`}
                  title="Edit"
                >
                  <Edit size={16} />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => onDelete(secret.name)}
                  disabled={deletingName === secret.name}
                  className="h-11 w-11 hover:text-red-400 hover:bg-red-500/15"
                  aria-label={`Delete ${secret.name}`}
                  title="Delete"
                >
                  <Trash2 size={16} />
                </Button>
              </div>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-mono text-shell-text-secondary truncate">
                {secret.value}
              </span>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => onReveal(secret.name)}
                className="h-11 w-11 shrink-0"
                aria-label={secret.revealed ? `Hide ${secret.name}` : `Reveal ${secret.name}`}
                title={secret.revealed ? "Hide" : "Reveal"}
              >
                {secret.revealed ? <EyeOff size={16} /> : <Eye size={16} />}
              </Button>
            </div>
            {secret.description && (
              <p className="text-xs text-shell-text-secondary">{secret.description}</p>
            )}
            <div className="flex flex-wrap gap-1">
              {secret.agents.length === 0 ? (
                <span className="text-xs text-shell-text-tertiary">No agents</span>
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
            {auditOpenFor === secret.name && (
              <div className="pt-2 border-t border-white/5">
                <p className="text-[11px] uppercase tracking-wider text-shell-text-tertiary mb-1.5">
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
                        className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs"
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
              </div>
            )}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
