import type { ReactNode } from "react";

interface Props {
  title: string;
  maximized?: boolean;
  onInstall?: () => void;
  // The open install panel hangs off the install button's corner of the bar.
  installPanel?: ReactNode;
  onClose: () => void;
  onMinimize: () => void;
  onMaximize: () => void;
}

// The title bar of the classic look, unchanged: macOS-style traffic lights.
// Icons appear inside each button when the user hovers anywhere on the group
// (hover state is shared across all three). The window frame choice (Islands,
// Glass frame) belongs to the glass look only.
export function ClassicTitleBar({
  title,
  maximized = false,
  onInstall,
  installPanel,
  onClose,
  onMinimize,
  onMaximize,
}: Props) {
  return (
    <div className="window-titlebar flex items-center h-8 px-3 shrink-0 bg-shell-surface select-none cursor-default">
      <div className="flex gap-1.5 items-center group/traffic">
        <button
          className="w-3 h-3 rounded-full bg-traffic-close hover:brightness-110 flex items-center justify-center"
          onClick={(e) => { e.stopPropagation(); onClose(); }}
          aria-label="Close window"
          title="Close"
        >
          <svg
            className="opacity-0 group-hover/traffic:opacity-100 transition-opacity duration-100"
            width="7" height="7" viewBox="0 0 7 7"
            style={{ color: "rgba(0,0,0,0.55)" }}
          >
            <path d="M1.5 1.5L5.5 5.5M5.5 1.5L1.5 5.5" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
          </svg>
        </button>
        <button
          className="w-3 h-3 rounded-full bg-traffic-minimize hover:brightness-110 flex items-center justify-center"
          onClick={(e) => { e.stopPropagation(); onMinimize(); }}
          aria-label="Minimize window"
          title="Minimize"
        >
          <svg
            className="opacity-0 group-hover/traffic:opacity-100 transition-opacity duration-100"
            width="7" height="7" viewBox="0 0 7 7"
            style={{ color: "rgba(0,0,0,0.55)" }}
          >
            <path d="M1 3.5H6" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
          </svg>
        </button>
        <button
          className="w-3 h-3 rounded-full bg-traffic-maximize hover:brightness-110 flex items-center justify-center"
          onClick={(e) => { e.stopPropagation(); onMaximize(); }}
          aria-label={maximized ? "Restore window" : "Maximize window"}
          title={maximized ? "Restore" : "Maximize"}
        >
          {maximized ? (
            /* Inward arrows = restore */
            <svg
              className="opacity-0 group-hover/traffic:opacity-100 transition-opacity duration-100"
              width="7" height="7" viewBox="0 0 7 7"
              style={{ color: "rgba(0,0,0,0.55)" }}
            >
              <path d="M4.5 1V2.5H6M6 2.5L4 4.5" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round" fill="none" />
              <path d="M2.5 6V4.5H1M1 4.5L3 2.5" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round" fill="none" />
            </svg>
          ) : (
            /* Outward arrows = maximize */
            <svg
              className="opacity-0 group-hover/traffic:opacity-100 transition-opacity duration-100"
              width="7" height="7" viewBox="0 0 7 7"
              style={{ color: "rgba(0,0,0,0.55)" }}
            >
              <path d="M1 3V1H3M1 1L3 3" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round" fill="none" />
              <path d="M6 4V6H4M6 6L4 4" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round" fill="none" />
            </svg>
          )}
        </button>
      </div>
      <div className="flex-1 text-center text-xs text-shell-text-secondary truncate">
        {title}
      </div>
      <div className="w-12 flex items-center justify-end">
        {onInstall && (
          <button
            className="flex items-center justify-center w-5 h-5 rounded opacity-50 hover:opacity-90 hover:bg-shell-surface-hover transition-opacity"
            onClick={(e) => {
              e.stopPropagation();
              onInstall();
            }}
            aria-label={`Install ${title} as app`}
            title={`Install ${title}`}
          >
            <svg width="11" height="11" viewBox="0 0 11 11" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round">
              <path d="M5.5 1v6M2.5 5l3 3 3-3" />
              <path d="M1 9h9" />
            </svg>
          </button>
        )}
        {installPanel}
      </div>
    </div>
  );
}
