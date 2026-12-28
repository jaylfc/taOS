import { DockIcon } from "../DockIcon";
import { pinnedAppId } from "@/registry/app-registry";
import { useLookStore } from "@/stores/look-store";
import { Glass } from "@/components/glass/Glass";
import type { DockVariantProps } from "./MacosDock";

export function WindowsTaskbar({
  pinned,
  windows,
  onAppClick,
  onLaunchpadOpen,
  iconSize = "medium",
  position = "bottom",
}: DockVariantProps) {
  const look = useLookStore((s) => s.look);
  const runningAppIds = windows.map((w) => w.appId);
  // Matched by the app a pin launches -- see MacosDock for why the pin id
  // itself will not do.
  const pinnedAppIds = pinned.map(pinnedAppId);
  const runningNotPinned = runningAppIds.filter((id) => !pinnedAppIds.includes(id));
  const items = [...pinned, ...runningNotPinned];
  const isLeft = position === "left";

  const containerClassName = isLeft
    ? "fixed top-0 bottom-0 left-0 flex flex-col items-center gap-1 py-2 z-[9999] select-none"
    : "fixed bottom-0 left-0 right-0 flex items-center gap-1 px-2 z-[9999] select-none";

  const content = (
    <>
      <button
        onClick={onLaunchpadOpen}
        className="flex items-center justify-center w-10 h-10 rounded-md bg-shell-surface hover:bg-shell-surface-active transition-colors"
        aria-label="Start"
        title="Start"
      >
        <svg width="18" height="18" viewBox="0 0 16 16" className="text-shell-text" fill="currentColor">
          <rect x="1" y="1" width="6" height="6" rx="1" />
          <rect x="9" y="1" width="6" height="6" rx="1" />
          <rect x="1" y="9" width="6" height="6" rx="1" />
          <rect x="9" y="9" width="6" height="6" rx="1" />
        </svg>
      </button>

      <div className={isLeft ? "h-px w-7 bg-shell-border my-1" : "w-px h-7 bg-shell-border mx-1"} />

      <div className={isLeft ? "flex flex-col items-center gap-1" : "flex items-center gap-1"}>
        {items.map((appId) => (
          <DockIcon
            key={appId}
            appId={appId}
            isRunning={runningAppIds.includes(pinnedAppId(appId))}
            onClick={() => onAppClick(appId)}
            size={iconSize}
          />
        ))}
      </div>
    </>
  );

  if (look === "glass") {
    return (
      <Glass
        data-testid="dock-variant-windows-taskbar"
        radius={0}
        className={containerClassName}
        style={{
          [isLeft ? "width" : "height"]: "var(--spacing-dock-h)",
        }}
      >
        {content}
      </Glass>
    );
  }

  return (
    <div
      data-testid="dock-variant-windows-taskbar"
      className={containerClassName}
      style={{
        [isLeft ? "width" : "height"]: "var(--spacing-dock-h)",
        backgroundColor: "var(--color-dock-bg)",
        [isLeft ? "borderRight" : "borderTop"]: "1px solid var(--color-dock-border)",
        boxShadow: "var(--shadow-dock)",
      }}
    >
      {content}
    </div>
  );
}
