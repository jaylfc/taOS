import { useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronLeft } from "lucide-react";

/**
 * MobileSplitView — iOS 26-style navigation primitive for list/detail apps.
 *
 * On desktop (>= breakpoint), renders both panes side-by-side as a classic
 * master/detail split. On mobile, shows one pane at a time and slides
 * between them with a spring-like easing. Back navigation returns to the
 * list with a chevron + list title, matching the iOS UINavigationController
 * pattern.
 *
 * Apps pass `list` and `detail` as ReactNodes plus `selectedId` to drive
 * which pane is visible. The parent still owns state — we just render.
 */

interface Props {
  list: ReactNode;
  detail: ReactNode | null;
  selectedId: string | null;
  onBack: () => void;
  /** Title shown next to the back chevron on mobile */
  listTitle?: string;
  /** Optional title for the detail view, shown centred in the mobile nav */
  detailTitle?: string;
  /** Optional right-side actions for the mobile detail nav */
  detailActions?: ReactNode;
  /** Optional right-side actions for the mobile list nav */
  listActions?: ReactNode;
  /** Breakpoint in px below which we collapse to single-pane (default 768) */
  breakpoint?: number;
  /** Fixed list width on desktop (default 280) */
  listWidth?: number;
  /** Mobile only: omit the detail nav bar when the detail pane supplies its own header and back control */
  hideDetailNav?: boolean;
}

export function MobileSplitView({
  list,
  detail,
  selectedId,
  onBack,
  listTitle = "",
  detailTitle = "",
  detailActions,
  listActions,
  breakpoint = 768,
  listWidth = 280,
  hideDetailNav = false,
}: Props) {
  const [isMobile, setIsMobile] = useState(
    () => typeof window !== "undefined" && window.innerWidth < breakpoint,
  );
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const mql = window.matchMedia(`(max-width: ${breakpoint - 1}px)`);
    const update = () => setIsMobile(mql.matches);
    update();
    mql.addEventListener("change", update);
    return () => mql.removeEventListener("change", update);
  }, [breakpoint]);

  const showingDetail = selectedId !== null;

  // Before the desktop return below: the number of hooks must not change when
  // the window crosses the breakpoint.
  // The slider track is twice the viewport width with overflow:hidden on the
  // outer container. When focus moves into a pane that's currently translated
  // off-screen (e.g. an auto-selected detail view that mounts before the
  // transform settles), the browser scrolls the outer container to bring the
  // focused element into view — even with overflow:hidden, scrollLeft can be
  // moved programmatically. That layers on top of the translateX, doubling
  // the offset and pushing the active pane off-screen entirely. Reset
  // scrollLeft to 0 whenever it drifts.
  useEffect(() => {
    const node = containerRef.current;
    if (!node) return;
    const reset = () => {
      if (node.scrollLeft !== 0) node.scrollLeft = 0;
    };
    reset();
    node.addEventListener("scroll", reset, { passive: true });
    return () => node.removeEventListener("scroll", reset);
  }, [showingDetail, isMobile]);

  // Desktop: traditional side-by-side layout.
  // flex-1 + min-w-0 so the split view fills its flex-container parent —
  // without these, a flex item's default flex-basis:auto makes the split
  // view shrink to the intrinsic (min-content) size of its children,
  // starving the detail pane's toolbar of horizontal space.
  if (!isMobile) {
    return (
      <div className="flex h-full min-h-0 overflow-hidden flex-1 min-w-0">
        <aside
          style={{ width: listWidth }}
          className="shrink-0 border-r border-white/5 overflow-y-auto"
        >
          {list}
        </aside>
        <section className="flex-1 min-w-0 min-h-0 overflow-hidden flex flex-col">
          {/* Detail actions (defect A): callers pass desktop-gated actions
              (e.g. MessagesApp's AgentActions header) through detailActions;
              the desktop branch used to drop them, so the actions only ever
              appeared in the mobile nav. Render them above the detail pane;
              callers that pass nothing (ContactsApp passes them mobile-only)
              are unaffected. */}
          {detailActions && (
            <div className="shrink-0 flex items-center justify-end gap-1.5 px-3 py-1.5 border-b border-white/5">
              {detailActions}
            </div>
          )}
          <div className="flex-1 min-h-0 overflow-hidden">{detail}</div>
        </section>
      </div>
    );
  }

  // Mobile: single-pane with slide transition
  return (
    <div ref={containerRef} data-testid="mobile-split-view" style={{ position: "relative", height: "100%", width: "100%", overflow: "hidden" }}>
      {/* Slider track — two panes each 100%, translated by view state */}
      <div
        style={{
          display: "flex",
          flexDirection: "row",
          width: "200%",
          height: "100%",
          transform: showingDetail ? "translateX(-50%)" : "translateX(0)",
          transition: "transform 320ms cubic-bezier(0.32, 0.72, 0, 1)",
        }}
      >
        {/* List pane — 50% of track = 100% of viewport */}
        <div style={{ width: "50%", height: "100%", display: "flex", flexDirection: "column", minHeight: 0, overflow: "hidden" }}>
          {listActions && (
            <MobileNavBar title={listTitle} rightActions={listActions} />
          )}
          <div style={{ flex: 1, overflowY: "auto" }}>{list}</div>
        </div>

        {/* Detail pane — 50% of track = 100% of viewport */}
        <div style={{ width: "50%", height: "100%", display: "flex", flexDirection: "column", minHeight: 0, overflow: "hidden" }}>
          {!hideDetailNav && <MobileNavBar
            title={detailTitle}
            leftAction={
              <button
                onClick={onBack}
                className="flex min-h-[44px] items-center gap-0.5 -ml-1 text-accent-strong py-1 pr-2 pl-1 rounded-full active:opacity-60 transition-opacity"
                aria-label={`Back to ${listTitle || "list"}`}
              >
                <ChevronLeft size={20} strokeWidth={2.5} />
                <span className="text-[15px] font-medium truncate max-w-[100px]">
                  {listTitle || "Back"}
                </span>
              </button>
            }
            rightActions={detailActions}
          />}
          <div style={{ flex: 1, overflowY: "auto" }}>{detail}</div>
        </div>
      </div>
    </div>
  );
}

/**
 * iOS 26-style mobile nav bar — frosted glass, centred title, optional
 * left/right accessories. Used inside MobileSplitView on mobile only.
 */
function MobileNavBar({
  title,
  leftAction,
  rightActions,
}: {
  title?: string;
  leftAction?: ReactNode;
  rightActions?: ReactNode;
}) {
  const hasTitle = !!title;
  return (
    <div
      className="shrink-0"
      style={{
        display: "flex",
        flexDirection: "column",
        // The page's own colour, see-through: the glass token stays dark in
        // the light theme outside the colour sets.
        background: "color-mix(in srgb, var(--color-shell-bg) 72%, transparent)",
        backdropFilter: "blur(20px) saturate(180%)",
        WebkitBackdropFilter: "blur(20px) saturate(180%)",
        borderBottom: "1px solid var(--color-shell-border)",
        // Extend the bar's background up behind the status bar so the top
        // safe-area strip matches the bar, not the document body.
        paddingTop: "env(safe-area-inset-top, 0px)",
      }}
    >
      {/* Top row — back button / actions */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          padding: "0 12px",
          height: 44,
        }}
      >
        <div style={{ flex: 1, minWidth: 0, display: "flex", alignItems: "center" }}>{leftAction}</div>
        <div style={{ flex: "0 0 auto", display: "flex", alignItems: "center", justifyContent: "flex-end", gap: 4 }}>
          {rightActions}
        </div>
      </div>
      {/* Second row — title on its own line, can wrap, ellipsises at 2 lines */}
      {hasTitle && (
        <div
          style={{
            padding: "0 16px 10px",
            fontSize: 22,
            fontWeight: 700,
            color: "var(--color-shell-text)",
            letterSpacing: "-0.3px",
            lineHeight: 1.2,
            wordBreak: "break-word",
            overflow: "hidden",
            display: "-webkit-box",
            WebkitLineClamp: 2,
            WebkitBoxOrient: "vertical",
          }}
        >
          {title}
        </div>
      )}
    </div>
  );
}
