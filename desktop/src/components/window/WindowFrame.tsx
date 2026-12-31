import { useState, type CSSProperties, type ReactNode } from "react";
import * as icons from "lucide-react";
import { Glass } from "@/components/glass/Glass";
import { useDeviceMode } from "@/hooks/use-device-mode";
import type { FrameStyle } from "@/stores/look-store";
import { ClassicTitleBar } from "./ClassicTitleBar";
import { useRowHover } from "./use-row-hover";
import { windowEdge } from "./window-edge";

// The window frame is the chrome around a window's content. The classic look
// keeps its own title bar; the glass look has two styles:
//   islands (default): the title buttons and the app icon + name float above
//     the window as separate glass pills, the wallpaper showing between them.
//     Costs 48px of height per window. The focused window's pills are full
//     colour; an unfocused window's fade, and with hideInactiveIslands on they
//     drop to the app name as text only (pointing at the ROW brings them back).
//   glass: the window is a pane of glass and the content is a card laid into
//     it, with three ring buttons in the title row.
//
// Geometry and the button symbols follow the approved mockups
// (design/window-frames/frames-mock-source.html, .DB islands and .DC glass).
// This component is presentational: Window.tsx owns the store reads, the drag
// wiring and the window animation, and passes the frame style, focus and
// hide-inactive flag in.
//
// Every style renders the SAME tree: shell > [pane] [title row] [content box].
// Only class names and the parts before the content box differ, so switching the
// look or the frame never remounts the app inside (a terminal would lose its
// session). Keep the content box at that one place in the tree.

// The three window-button symbols, as in the approved pictures: close (x),
// minimise (a dash), full size / restore (squares). Strokes, not fills.
const CLOSE_PATH = "M2 2l6 6M8 2l-6 6";
const MIN_PATH = "M1.5 5h7";
const FULL_PATH = "M2 2h6v6H2z";
const RESTORE_PATH = "M1.5 3.5h5v5h-5zM3.5 3.5v-2h5v5h-2";

// The glass frame's ring buttons (picture C): a 15px ring inside a 24px button
// (24px from centre to centre, so 9px of gap), the ring in the text colour, or
// the accent colour on the focused window's close button.
const ringStyle: CSSProperties = {
  boxShadow: "inset 0 0 0 1.7px var(--color-shell-text-tertiary)",
};
const accentRingStyle: CSSProperties = {
  boxShadow: "inset 0 0 0 1.7px var(--color-accent)",
};

function SymbolIcon({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 10 10" width="8" height="8" aria-hidden="true">
      <path d={d} fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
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
  frameStyle: FrameStyle | "classic";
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
  // The open install panel. Classic hangs it off the title bar, the glass look
  // off the content.
  installPanel?: ReactNode;
  onClose: () => void;
  onMinimize: () => void;
  onMaximize: () => void;
  children: ReactNode;
}

// The row of window buttons. Islands: three line symbols on a glass pill
// (picture B). Glass frame: three rings with the symbol inside (picture C).
//
// The pills carry NO tabIndex: the three buttons are focusable themselves. When
// the islands are hidden they stay mounted at opacity 0 (still focusable), so
// tabbing into a hidden window lands on Close and the element is never
// unmounted out from under the keyboard (point 6 of bus 16761).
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
  if (variant === "islands") {
    // Picture B: 32x28 buttons, 14px radius, the symbol in the text colour.
    const btn =
      "w-8 h-7 rounded-xl flex items-center justify-center text-shell-text-secondary transition-colors hover:bg-white/15 hover:text-shell-text focus:outline-none focus-visible:ring-2 focus-visible:ring-accent-strong";
    return (
      <span className="group flex items-center gap-0" data-testid="frame-buttons">
        <button
          className={btn}
          onClick={(e) => { e.stopPropagation(); onClose(); }}
          aria-label="Close window"
          title="Close"
        >
          <SymbolIcon d={CLOSE_PATH} />
        </button>
        <button
          className={btn}
          onClick={(e) => { e.stopPropagation(); onMinimize(); }}
          aria-label="Minimize window"
          title="Minimize"
        >
          <SymbolIcon d={MIN_PATH} />
        </button>
        <button
          className={btn}
          onClick={(e) => { e.stopPropagation(); onMaximize(); }}
          aria-label={maximized ? "Restore window" : "Maximize window"}
          title={maximized ? "Restore" : "Maximize"}
        >
          <SymbolIcon d={maximized ? RESTORE_PATH : FULL_PATH} />
        </button>
      </span>
    );
  }
  // Glass frame (picture C): a 15px ring in a 24x24 button, 24px centre to
  // centre (no gap; round 4 point 1 of bus 16801). The ring lives on an inner
  // 15px span so the button keeps its own background for the hover state, and
  // the symbol sits inside it. The ring is the text colour (accent on the
  // focused close); the 8px symbol inside is in the text colour and shown only
  // when the pointer is over the group or a button has keyboard focus, so it
  // is never a near-black mark on a black ring at rest (point 7 of bus 16761).
  // The focus ring is the SAME utility the islands variant uses
  // (focus-visible:ring-2, box-shadow based) — round 4 point 3. It cannot
  // collide with the resting ring: that one sits on the inner 15px span, so
  // the button's own box-shadow is free.
  // The symbol now sits inside the inner ring span (a grandchild of the button),
  // so the hide/reveal selectors are descendant ([&_svg]) not direct-child
  // ([&>svg]): at rest the symbol is opacity 0 (empty rings, as in the approved
  // picture C), and it fades in on pointer-over the group or keyboard focus.
  const btn =
    "w-[24px] h-[24px] flex items-center justify-center rounded-full text-shell-text [&_svg]:opacity-0 [&_svg]:transition-opacity group-hover:[&_svg]:opacity-100 group-focus-within:[&_svg]:opacity-100 focus-visible:[&_svg]:opacity-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent-strong";
  const ring =
    "w-[15px] h-[15px] rounded-full flex items-center justify-center";
  return (
    <span className="group flex items-center" data-testid="frame-buttons">
      <button
        className={btn}
        data-testid="frame-button"
        onClick={(e) => { e.stopPropagation(); onClose(); }}
        aria-label="Close window"
        title="Close"
      >
        <span className={ring} style={focused ? accentRingStyle : ringStyle} data-testid="frame-ring">
          <SymbolIcon d={CLOSE_PATH} />
        </span>
      </button>
      <button
        className={btn}
        data-testid="frame-button"
        onClick={(e) => { e.stopPropagation(); onMinimize(); }}
        aria-label="Minimize window"
        title="Minimize"
      >
        <span className={ring} style={ringStyle} data-testid="frame-ring">
          <SymbolIcon d={MIN_PATH} />
        </span>
      </button>
      <button
        className={btn}
        data-testid="frame-button"
        onClick={(e) => { e.stopPropagation(); onMaximize(); }}
        aria-label={maximized ? "Restore window" : "Maximize window"}
        title={maximized ? "Restore" : "Maximize"}
      >
        <span className={ring} style={ringStyle} data-testid="frame-ring">
          <SymbolIcon d={maximized ? RESTORE_PATH : FULL_PATH} />
        </span>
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
  installPanel,
  onClose,
  onMinimize,
  onMaximize,
  children,
}: WindowFrameProps) {
  const deviceMode = useDeviceMode();
  const isPhone = deviceMode !== "desktop";
  const classic = frameStyle === "classic";
  const glass = frameStyle === "glass";
  // On a phone there is no islands row (the phone has its own header).
  const islandsRow = frameStyle === "islands" && !isPhone;
  const canHide = islandsRow && !focused && hideInactiveIslands;
  const [rowRef, hoverIslands] = useRowHover<HTMLDivElement>(canHide);
  const [focusWithin, setFocusWithin] = useState(false);

  // The islands come back on hover of the ROW (not the whole window) AND on
  // keyboard focus inside them (the card requires them to stay reachable by
  // keyboard and screen reader).
  const textOnly = canHide && !hoverIslands && !focusWithin;
  const frameAttrs = classic
    ? {}
    : {
        "data-testid": "window-frame",
        "data-frame-style": frameStyle,
        "data-focused": focused ? "true" : "false",
        "data-hide-inactive": hideInactiveIslands ? "true" : "false",
        "data-islands-text-only": textOnly ? "true" : "false",
      };
  const buttons = { focused, maximized, onClose, onMinimize, onMaximize };
  const edge = windowEdge(focused, maximized || isPhone);

  // Glass frame: one pane of glass, the content a card laid into it, three ring
  // buttons in the title row. The pane is a real <Glass> so reduce effects are
  // honoured. It lies BEHIND the row and the content (a sibling, not their
  // parent), so the content keeps its place in the tree. Maximalised windows
  // reach the screen edges, so the pane loses its rounded corners there.
  // Window.tsx keeps the chrome box transparent and unclipped so the pane reads
  // as glass, not as a sheet on an opaque background (point 1 of bus 16761).
  const pane = glass && (
    <Glass
      radius={maximized ? 0 : 24}
      over="wallpaper"
      className={`absolute inset-0 ${edge}`}
      data-testid="frame-glass-pane"
    />
  );

  let titleRow: ReactNode = null;
  if (classic) {
    titleRow = (
      <ClassicTitleBar
        title={title}
        maximized={maximized}
        onInstall={onInstall}
        installPanel={installPanel}
        onClose={onClose}
        onMinimize={onMinimize}
        onMaximize={onMaximize}
      />
    );
  } else if (glass) {
    titleRow = (
      <div className="window-titlebar relative flex items-center gap-2.5 h-9 px-2 shrink-0 select-none cursor-default">
        <WindowButtons variant="glass" {...buttons} />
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
    );
  } else if (islandsRow) {
    const IconComp = appIconComponent(iconName);
    const pillDim = !focused ? "opacity-60" : "";
    // The buttons and the app icon + name float as separate glass pills above
    // the window; the wallpaper shows between them.
    // Islands row: always 48px. The gaps between the pills let clicks and
    // drags through to whatever lies behind; only the pills drag (they carry
    // the window-titlebar class). The pills carry no tabIndex: the buttons
    // are focusable themselves, and when hidden they stay mounted at
    // opacity 0 so tabbing in lands on Close and never unmounts it. Only
    // THIS row brings the hidden islands back on hover (point 5), not the
    // whole window. Maximalised windows reach the screen edges, so the
    // content card loses its rounded corners there.
    titleRow = (
      <div
        ref={rowRef}
        className="relative flex items-center gap-2 h-12 shrink-0 px-1 pointer-events-none"
      >
        {/* Buttons island. Always mounted; with hide-inactive on an unfocused
            window it drops to opacity 0, leaves the flow (so the title text
            sits flush at the left edge, as in the approved picture) and goes
            pointer-events-none (so it cannot steal clicks meant for a window
            behind it). It stays keyboard-focusable, and focus-within brings it
            back, so tabbing in never unmounts it (point 6 of bus 16761). */}
        <Glass
          radius={20}
          over="wallpaper"
          role="group"
          aria-label="Window buttons"
          className={`window-titlebar h-10 px-1.5 flex items-center cursor-default transition-opacity ${
            textOnly
              ? "absolute left-1 top-1 opacity-0 pointer-events-none"
              : `pointer-events-auto ${pillDim}`
          }`}
          data-testid="frame-island-buttons"
        >
          <WindowButtons variant="islands" {...buttons} />
        </Glass>
        {/* Title island: icon + name, the same element in both states. In
            text-only mode the data-text-only attribute plus the tokens.css
            rule strip the pane, rim and blur, leaving just the icon and name. */}
        <Glass
          radius={20}
          over="wallpaper"
          role="group"
          aria-label={title}
          data-text-only={textOnly ? "true" : "false"}
          className={`window-titlebar h-10 flex items-center gap-2 pointer-events-auto cursor-default max-w-[55%] transition-opacity ${
            textOnly ? "px-0" : `px-3.5 ${pillDim}`
          }`}
          data-testid="frame-island-title"
        >
          <IconComp size={16} className="text-shell-text shrink-0" />
          <span className="text-xs text-shell-text truncate">{title}</span>
        </Glass>
        {onInstall && (
          <Glass
            radius={20}
            over="wallpaper"
            role="group"
            aria-label={`Install ${title}`}
            className={`window-titlebar h-10 px-1.5 flex items-center cursor-default transition-opacity ${
              textOnly
                ? "absolute right-1 top-1 opacity-0 pointer-events-none"
                : `pointer-events-auto ${pillDim}`
            }`}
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
      </div>
    );
  }

  // The content box: the only place a background, border, shadow and the scroll
  // are painted, so the islands float over the wallpaper. In Islands it carries
  // the same thin rim as the pills (a 1px border in the shell border token,
  // stronger when focused), the accent line and the window shadow, focused deeper than unfocused
  // (point 3 of bus 16761). Window.tsx lets the pointer through its box in
  // Islands (the gaps in the row belong to what lies behind), so the content
  // takes it back here.
  let contentClass = "flex-1 min-h-0 overflow-auto bg-shell-bg-deep";
  if (glass) contentClass += " relative rounded-[17px]";
  else if (islandsRow) {
    contentClass += ` pointer-events-auto border rounded-[var(--spacing-window-radius)] ${
      focused
        ? "border-shell-border-strong shadow-[var(--shadow-window)]"
        : "border-shell-border shadow-[var(--shadow-window-unfocused)]"
    } ${maximized ? "rounded-none" : ""} ${edge}`;
  } else if (!classic) contentClass = "flex-1 min-h-0 overflow-hidden pointer-events-auto";

  return (
    <div
      {...frameAttrs}
      className={`flex flex-col h-full w-full ${glass ? "relative p-2" : ""}`}
      onFocus={() => setFocusWithin(true)}
      onBlur={(e) => {
        // Only collapse when focus leaves the whole frame.
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setFocusWithin(false);
      }}
    >
      {pane}
      {titleRow}
      <div className={contentClass} data-testid="frame-content">
        {/* The content box scrolls, so nothing in here may. */}
        <div className="relative h-full">
          <div className="h-full">{children}</div>
          {!classic && installPanel}
        </div>
      </div>
    </div>
  );
}
