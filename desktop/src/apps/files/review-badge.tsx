export const REVIEW_BADGE_STYLES: Record<string, string> = {
  approved: "bg-shell-ok/15 text-shell-ok border-shell-ok/20",
  changes_requested: "bg-warning-text/15 text-warning-text border-warning-text/20",
  awaiting_review: "bg-shell-surface text-shell-text-tertiary border-shell-border",
};

export const REVIEW_BADGE_LABEL: Record<string, string> = {
  approved: "Approved",
  changes_requested: "Changes requested",
  awaiting_review: "Awaiting review",
};

export function ReviewBadge({
  state,
  onClick,
}: {
  state: string | null;
  onClick?: () => void;
}) {
  if (!state) return null;
  const style = REVIEW_BADGE_STYLES[state] ?? REVIEW_BADGE_STYLES.awaiting_review;
  const label = REVIEW_BADGE_LABEL[state] ?? state;
  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        title={`Review state: ${label} (click to change)`}
        className={`shrink-0 text-[10px] px-1.5 py-0.5 rounded-full border ${style} hover:brightness-125 transition`}
      >
        {label}
      </button>
    );
  }
  return (
    <span
      className={`shrink-0 text-[10px] px-1.5 py-0.5 rounded-full border ${style}`}
      title={`Review state: ${label}`}
    >
      {label}
    </span>
  );
}
