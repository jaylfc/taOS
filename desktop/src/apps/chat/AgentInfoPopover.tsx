export type AgentInfo = {
  slug: string;
  framework: string;
  model: string;
  status: string;
  formerly?: string[];
  x: number;
  y: number;
};

/** The agent card opened from Messages ("View info"). */
export function AgentInfoPopover({ info, onClose }: { info: AgentInfo | null; onClose: () => void }) {
  if (!info) return null;
  return (
    <div
      role="dialog"
      aria-label={`Agent info for @${info.slug}`}
      className="fixed z-50 bg-shell-surface border border-shell-border rounded-lg shadow-xl p-3 text-xs min-w-[200px]"
      style={{ top: info.y, left: info.x }}
      onMouseLeave={onClose}
    >
      <div className="font-semibold text-sm mb-1">@{info.slug}</div>
      {info.formerly?.length ? (
        <div className="opacity-70">
          formerly {info.formerly.map((h) => `@${h.replace(/^@/, "")}`).join(", ")}
        </div>
      ) : null}
      <div className="opacity-70">Framework: {info.framework}</div>
      <div className="opacity-70">Model: {info.model}</div>
      <div className="opacity-70">Status: {info.status}</div>
    </div>
  );
}
