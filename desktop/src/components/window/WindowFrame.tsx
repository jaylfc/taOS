import type { ReactNode } from "react";

// The window frame is the chrome around a window's content. Two styles ship:
//   islands (default): the title buttons, tabs and tools float above the window
//     as separate rounded pills, the wallpaper showing between them. Costs 48px
//     of height per window. The focused window's pills are full colour; an
//     unfocused window's fade, and with hideInactiveIslands on they drop to
//     text-only (no pill).
//   glass: the window is a pane of glass and the content is a card laid into
//     it. No floating islands.
//
// This component is presentational only: it takes the frame style, focus and
// hide-inactive flag as props so Window.tsx (which owns the store reads and the
// drag/resize wiring) stays thin, and so the frame can be tested without the
// whole desktop.

export type FrameStyle = "islands" | "glass";

export function parseFrameStyleDom(raw: string | null | undefined): FrameStyle {
  return raw === "glass" ? "glass" : "islands";
}

// Class for the floating islands row. The islands style reserves 48px (h-12)
// for the row of pills; text-only (unfocused + hide) drops the pill background.
export function framePillClass(
  style: FrameStyle,
  focused: boolean,
  hideInactive: boolean,
): string {
  if (style !== "islands") return "";
  const textOnly = !focused && hideInactive;
  return textOnly ? "frame-islands-text-only" : "h-12 frame-islands-pill";
}

export interface WindowFrameProps {
  frameStyle: FrameStyle;
  focused: boolean;
  hideInactiveIslands: boolean;
  title: string;
  // Whether the running app is one of ours (side list can become part of the
  // glass). Foreign apps get the glass edge and a slim title row instead.
  appIsOurs?: boolean;
  onClose: () => void;
  onMinimize: () => void;
  onMaximize: () => void;
  maximized?: boolean;
  children: ReactNode;
}

function TrafficLights({
  onClose,
  onMinimize,
  onMaximize,
  maximized,
}: {
  onClose: () => void;
  onMinimize: () => void;
  onMaximize: () => void;
  maximized?: boolean;
}) {
  return (
    <div className="flex gap-1.5 items-center group/traffic">
      <button
        className="w-3 h-3 rounded-full bg-traffic-close hover:brightness-110 flex items-center justify-center"
        onClick={(e) => { e.stopPropagation(); onClose(); }}
        aria-label="Close window"
        title="Close"
      />
      <button
        className="w-3 h-3 rounded-full bg-traffic-minimize hover:brightness-110 flex items-center justify-center"
        onClick={(e) => { e.stopPropagation(); onMinimize(); }}
        aria-label="Minimize window"
        title="Minimize"
      />
      <button
        className="w-3 h-3 rounded-full bg-traffic-maximize hover:brightness-110 flex items-center justify-center"
        onClick={(e) => { e.stopPropagation(); onMaximize(); }}
        aria-label={maximized ? "Restore window" : "Maximize window"}
        title={maximized ? "Restore" : "Maximize"}
      />
    </div>
  );
}

export function WindowFrame({
  frameStyle,
  focused,
  hideInactiveIslands,
  title,
  appIsOurs = false,
  onClose,
  onMinimize,
  onMaximize,
  maximized = false,
  children,
}: WindowFrameProps) {
  const textOnly = frameStyle === "islands" && !focused && hideInactiveIslands;
  const pillClass = framePillClass(frameStyle, focused, hideInactiveIslands);

  const frameAttrs = {
    "data-testid": "window-frame",
    "data-frame-style": frameStyle,
    "data-focused": focused ? "true" : "false",
    "data-hide-inactive": hideInactiveIslands ? "true" : "false",
    "data-islands-text-only": textOnly ? "true" : "false",
  } as const;

  if (frameStyle === "glass") {
    // Glass frame: the window is a pane of glass, the content a card laid into
    // it. Our own apps fold the side list into the glass (the card body carries
    // a data attribute the app can hang its side list on); foreign apps get the
    // glass edge and a slim title row only.
    return (
      <div
        {...frameAttrs}
        data-app-is-ours={appIsOurs ? "true" : "false"}
        className="flex flex-col h-full rounded-[var(--spacing-window-radius)] overflow-hidden border border-shell-border-strong"
      >
        <div className="flex items-center h-9 px-3 shrink-0" data-testid="frame-titlebar">
          <TrafficLights
            onClose={onClose}
            onMinimize={onMinimize}
            onMaximize={onMaximize}
            maximized={maximized}
          />
          <div className="flex-1 text-center text-xs text-shell-text-secondary truncate px-2">
            {title}
          </div>
          <div className="w-12" />
        </div>
        <div className="flex-1 p-2" data-testid="frame-card">
          <div
            className="h-full rounded-[calc(var(--spacing-window-radius)-6px)] overflow-auto bg-shell-bg-deep"
            data-glass-body={appIsOurs ? "folded" : "slim"}
          >
            {children}
          </div>
        </div>
      </div>
    );
  }

  // Islands frame: buttons, tabs and tools float as separate pills above the
  // window. Each island is its own rounded group; the wallpaper shows between.
  return (
    <div
      {...frameAttrs}
      className="flex flex-col h-full overflow-hidden"
    >
      <div className={`flex items-center gap-2 px-2 shrink-0 ${pillClass}`} data-testid="frame-islands-row">
        <span className="rounded-full bg-shell-surface px-2 py-1 flex items-center" data-testid="frame-island">
          <TrafficLights
            onClose={onClose}
            onMinimize={onMinimize}
            onMaximize={onMaximize}
            maximized={maximized}
          />
        </span>
        <span
          className="rounded-full bg-shell-surface px-3 py-1 text-xs text-shell-text truncate max-w-[40%]"
          data-testid="frame-island"
        >
          {title}
        </span>
        <span className="flex-1" />
        <span
          className="rounded-full bg-shell-surface px-2 py-1 flex items-center gap-1"
          data-testid="frame-island"
        >
          <span className="text-xs text-shell-text-tertiary">tools</span>
        </span>
      </div>
      <div className="flex-1 overflow-hidden rounded-[var(--spacing-window-radius)]">
        {children}
      </div>
    </div>
  );
}