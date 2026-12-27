import { useState, type ReactNode } from "react";
import * as icons from "lucide-react";
import { Glass } from "@/components/glass/Glass";
import { useDeviceMode } from "@/hooks/use-device-mode";
import type { FrameStyle } from "@/stores/look-store";

// The window frame is the chrome around a window's content. Two styles ship:
//   islands (default): the title buttons and the app icon + name float above
//     the window as separate glass pills, the wallpaper showing between them.
//     Costs 48px of height per window. The focused window's pills are full
//     colour; an unfocused window's fade, and with hideInactiveIslands on they
//     drop to the app name as text only (pointing at the row brings them back).
//   glass: the window is a pane of glass and the content is a card laid into
//     it, with three ring buttons in the title row.
//
// Geometry and the button symbols follow the approved mockups
// (design/window-frames/frames-mock-source.html, .DB islands and .DC glass).
// This component is presentational: Window.tsx owns the store reads, the drag
// wiring and the window animation, and passes the frame style, focus and
// hide-inactive flag in.

// The three window-button symbols, as in the approved pictures: close (x),
// minimise (a dash), full size / restore (squares). Strokes, not fills, so the
// islands show them as line symbols (picture B) and the glass frame as rings
// with the symbol inside (picture C).
const CLOSE_PATH = "M2 2l6 6M8 2l-6 6";
const MIN_PATH = "M1.5 5h7";
const FULL_PATH = "M2 2h6v6H2z";
const RESTORE_PATH = "M1.5 3.5h5v5h-5zM3.5 3.5v-2h5v5h-2";

// The glass frame's ring buttons: a 1.7px inset ring in the text colour, or the
// accent colour on the focused window's close button (picture C).
const ringStyle: React.CSSProperties = {
  boxShadow: "inset 0 0 0 1.7px var(--color-shell-text-tertiary)",
};
const accentRingStyle: React.CSSProperties = {
  boxShadow: "inset 0 0 0 1.7px var(--color-accent)",
};

function SymbolIcon({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 10 10" width="10" height="10" aria-hidden="true">
      <path d={d} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

// Resolve a registered app's lucide icon name the same way the dock and the
// launchpad do, so the islands' app icon matches the rest of the shell.
function appIconComponent(iconName: string): icons.LucideIcon {
  const pascal = iconName
    .split("-")
    .map((s) => s.charAt(0).toUpperCase() + s.slice(1))
    .join("");
  const comp = (icons as unknown as Record<string, icons.LucideIcon>)[pascal];
  return comp ?? icons.HelpCircle;
}

export interface WindowFrameProps {
  frameStyle: FrameStyle;
  focused: boolean;
  hideInactiveIslands: boolean;
  title: string;
  // The registered app's lucide icon name (e.g. "folder"), shown in the islands'
  // app island. Empty when the app is unknown.
  iconName?: string;
  maximized?: boolean;
  // The install-as-app button, shown as its own islands island only for
  // installable (PWA) apps on desktop; the glass frame keeps it in its title
  // row. Window.tsx owns the open/install state and passes the setter in.
  onInstall?: () => void;
  onClose: () => void;
  onMinimize: () => void;
  onMaximize: () => void;
  children: ReactNode;
}

// The row of window buttons. Islands: three line symbols on a glass pill
// (picture B). Glass frame: three rings with the symbol inside (picture C).
function WindowButtons({
  variant,
  focused,
  maximized,
  onClose,
  onMinimize,
  onMaximize,
}: {
  variant: "islands" | "glass";
  focused: boolean;
  maximized: boolean;
  onClose: () => void;
  onMinimize: () => void;
  onMaximize: () => void;
}) {
  const btn =
    variant === "islands"
      ? "w-8 h-7 rounded-xl flex items-center justify-center text-shell-text-secondary hover:bg-white/15 hover:text-shell-text"
      : "w-[15px] h-[15px] rounded-full flex items-center justify-center";
  return (
    <span className="flex items-center gap-0" data-testid="frame-buttons">
      <button
        className={btn}
        style={variant === "glass" ? (focused ? accentRingStyle : ringStyle) : undefined}
        onClick={(e) => { e.stopPropagation(); onClose(); }}
        aria-label="Close window"
        title="Close"
      >
        <SymbolIcon d={CLOSE_PATH} />
      </button>
      <button
        className={btn}
        style={variant === "glass" ? ringStyle : undefined}
        onClick={(e) => { e.stopPropagation(); onMinimize(); }}
        aria-label="Minimize window"
        title="Minimize"
      >
        <SymbolIcon d={MIN_PATH} />
      </button>
      <button
        className={btn}
        style={variant === "glass" ? ringStyle : undefined}
        onClick={(e) => { e.stopPropagation(); onMaximize(); }}
        aria-label={maximized ? "Restore window" : "Maximize window"}
        title={maximized ? "Restore" : "Maximize"}
      >
        <SymbolIcon d={maximized ? RESTORE_PATH : FULL_PATH} />
      </button>
    </span>
  );
}

export function WindowFrame({
  frameStyle,
  focused,
  hideInactiveIslands,
  title,
  iconName = "",
  maximized = false,
  onInstall,
  onClose,
  onMinimize,
  onMaximize,
  children,
}: WindowFrameProps) {
  const deviceMode = useDeviceMode();
  const isPhone = deviceMode !== "desktop";
  const [hoverIslands, setHoverIslands] = useState(false);
  const [focusWithin, setFocusWithin] = useState(false);

  // The islands come back on hover AND on keyboard focus inside them (the card
  // requires them to stay reachable by keyboard and screen reader).
  const textOnly =
    frameStyle === "islands" && !focused && hideInactiveIslands && !hoverIslands && !focusWithin;
  const frameAttrs = {
    "data-testid": "window-frame",
    "data-frame-style": frameStyle,
    "data-focused": focused ? "true" : "false",
    "data-hide-inactive": hideInactiveIslands ? "true" : "false",
    "data-islands-text-only": textOnly ? "true" : "false",
  } as const;

  // Glass frame: one pane of glass, the content a card laid into it, three ring
  // buttons in the title row. The pane is a real <Glass> so reduce effects and
  // the classic look are honoured. Maximalised windows reach the screen edges,
  // so the pane loses its rounded corners there.
  if (frameStyle === "glass") {
    return (
      <div {...frameAttrs} className="flex h-full w-full">
        <Glass
          radius={maximized ? 0 : 24}
          over="wallpaper"
          className={`flex flex-col h-full w-full p-2 ${maximized ? "rounded-none" : ""}`}
          data-testid="frame-glass-pane"
        >
          <div className="window-titlebar flex items-center gap-2.5 h-9 px-2 shrink-0 select-none cursor-default">
            <WindowButtons
              variant="glass"
              focused={focused}
              maximized={maximized}
              onClose={onClose}
              onMinimize={onMinimize}
              onMaximize={onMaximize}
            />
            <span className="flex-1 text-center text-xs text-shell-text-secondary truncate">
              {title}
            </span>
            {onInstall && (
              <button
                className="w-7 h-7 rounded-full flex items-center justify-center text-shell-text-secondary hover:bg-white/15 hover:text-shell-text"
                style={ringStyle}
                onClick={(e) => { e.stopPropagation(); onInstall(); }}
                aria-label={`Install ${title} as app`}
                title={`Install ${title}`}
              >
                <svg width="11" height="11" viewBox="0 0 11 11" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M5.5 1v6M2.5 5l3 3 3-3" />
                  <path d="M1 9h9" />
                </svg>
              </button>
            )}
            {!onInstall && <span className="w-7" />}
          </div>
          <div
            className="flex-1 min-h-0 overflow-hidden bg-shell-bg-deep rounded-[17px]"
            data-testid="frame-content"
          >
            {children}
          </div>
        </Glass>
      </div>
    );
  }

  // Islands frame: the buttons and the app icon + name float as separate glass
  // pills above the window; the wallpaper shows between them. The row is always
  // 48px so the content never jumps when focus changes. On a phone there is no
  // islands row (the phone has its own header).
  if (isPhone) {
    return (
      <div {...frameAttrs} className="flex flex-col h-full w-full">
        <div className="flex-1 min-h-0 overflow-hidden" data-testid="frame-content">
          {children}
        </div>
      </div>
    );
  }

  const IconComp = appIconComponent(iconName);
  const pillDim = !focused ? "opacity-60" : "";

  return (
    <div
      {...frameAttrs}
      className="flex flex-col h-full w-full"
      onMouseEnter={() => setHoverIslands(true)}
      onMouseLeave={() => setHoverIslands(false)}
      onFocus={() => setFocusWithin(true)}
      onBlur={(e) => {
        // Only collapse when focus leaves the whole frame.
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setFocusWithin(false);
      }}
    >
      {/* Islands row: always 48px. The gaps between the pills let clicks and
          drags through to whatever lies behind; only the pills drag (they carry
          the window-titlebar class). Each pill is keyboard focusable so the
          hidden islands stay reachable by keyboard and screen reader (the card
          requires it); focusing one brings the islands back. Maximalised windows
          reach the screen edges, so the content card loses its rounded corners
          there. */}
      <div className="flex items-center gap-2 h-12 shrink-0 px-1 pointer-events-none">
        {!textOnly ? (
          <>
            <Glass
              radius={20}
              over="wallpaper"
              tabIndex={0}
              role="group"
              aria-label="Window buttons"
              className={`window-titlebar h-10 px-1.5 flex items-center pointer-events-auto cursor-default focus:outline-none focus-visible:ring-2 focus-visible:ring-shell-border-strong ${pillDim}`}
              data-testid="frame-island-buttons"
            >
              <WindowButtons
                variant="islands"
                focused={focused}
                maximized={maximized}
                onClose={onClose}
                onMinimize={onMinimize}
                onMaximize={onMaximize}
              />
            </Glass>
            <Glass
              radius={20}
              over="wallpaper"
              tabIndex={0}
              role="group"
              aria-label={title}
              className={`window-titlebar h-10 px-3.5 flex items-center gap-2 pointer-events-auto cursor-default max-w-[55%] focus:outline-none focus-visible:ring-2 focus-visible:ring-shell-border-strong ${pillDim}`}
              data-testid="frame-island-title"
            >
              <IconComp size={16} className="text-shell-text shrink-0" />
              <span className="text-xs text-shell-text truncate">{title}</span>
            </Glass>
            {onInstall && (
              <Glass
                radius={20}
                over="wallpaper"
                tabIndex={0}
                role="group"
                aria-label={`Install ${title}`}
                className={`window-titlebar h-10 px-1.5 flex items-center pointer-events-auto cursor-default focus:outline-none focus-visible:ring-2 focus-visible:ring-shell-border-strong ${pillDim}`}
                data-testid="frame-island-install"
              >
                <button
                  className="w-8 h-7 rounded-xl flex items-center justify-center text-shell-text-secondary hover:bg-white/15 hover:text-shell-text"
                  onClick={(e) => { e.stopPropagation(); onInstall(); }}
                  aria-label={`Install ${title} as app`}
                  title={`Install ${title}`}
                >
                  <svg width="11" height="11" viewBox="0 0 11 11" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M5.5 1v6M2.5 5l3 3 3-3" />
                    <path d="M1 9h9" />
                  </svg>
                </button>
              </Glass>
            )}
          </>
        ) : (
          <Glass
            radius={20}
            over="wallpaper"
            tabIndex={0}
            role="group"
            aria-label={title}
            className={`window-titlebar h-10 px-3.5 flex items-center gap-2 pointer-events-auto cursor-default focus:outline-none focus-visible:ring-2 focus-visible:ring-shell-border-strong ${pillDim}`}
            data-testid="frame-island-title"
          >
            <IconComp size={16} className="text-shell-text shrink-0" />
            <span className="text-xs text-shell-text truncate">{title}</span>
          </Glass>
        )}
      </div>
      {/* Content: the only place a background, border, shadow and the scroll are
          painted, so the islands float over the wallpaper. One scroll container. */}
      <div
        className={`flex-1 min-h-0 overflow-auto bg-shell-bg-deep shadow-[var(--shadow-window)] ${
          maximized ? "" : "rounded-[var(--spacing-window-radius)]"
        }`}
        data-testid="frame-content"
      >
        {children}
      </div>
    </div>
  );
}