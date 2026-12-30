export function ConsentScopeBadge({
  scope,
  dropped,
  added,
}: {
  scope: string;
  dropped?: boolean;
  added?: boolean;
}) {
  if (dropped) {
    return (
      <span
        className="inline-flex items-center rounded px-2 py-1 text-xs font-mono text-shell-danger bg-shell-danger/10 border border-shell-danger/30"
        aria-label={`${scope} (dropped from request)`}
        data-state="dropped"
      >
        {scope}
      </span>
    );
  }
  if (added) {
    return (
      <span
        className="inline-flex items-center rounded px-2 py-1 text-xs font-mono text-shell-text bg-accent/10 border border-accent/30"
        aria-label={`${scope} (granted beyond request)`}
        data-state="added"
      >
        {scope}
      </span>
    );
  }
  return (
    <span
      className="inline-flex items-center rounded px-2 py-1 text-xs font-mono text-shell-text-secondary bg-shell-surface border border-shell-border"
      aria-label={scope}
      data-state="normal"
    >
      {scope}
    </span>
  );
}
