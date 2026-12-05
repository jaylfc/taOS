import type { WindowState } from "@/stores/process-store";
import type { DockIconSize, DockPosition } from "@/stores/dock-store";
import { DockIcon } from "../DockIcon";
import { pinnedAppId } from "@/registry/app-registry";

export interface DockVariantProps {
  pinned: string[];
  windows: WindowState[];
  onAppClick: (appId: string, location?: string) => void;
  onLaunchpadOpen: () => void;
  iconSize?: DockIconSize;
  position?: DockPosition;
}

function windowKey(w: WindowState): string {
  return `${w.appId}|${w.location ?? "host"}`;
}

function pinKey(pinId: string): string {
  // For pins, the key is just the pin id (which may be a desktop id with location encoded)
  // In practice, pins are matched by the app they launch, so we use pinnedAppId
  return pinId;
}

export function MacosDock({
  pinned,
  windows,
  onAppClick,
  onLaunchpadOpen,
  iconSize = "medium",
  position = "bottom",
}: DockVariantProps) {
  // Group windows by (appId, location) to support multiple copies from different locations
  const runningGroups = new Map<string, WindowState[]>();
  for (const w of windows) {
    const key = windowKey(w);
    if (!runningGroups.has(key)) runningGroups.set(key, []);
    runningGroups.get(key)!.push(w);
  }

  const runningNotPinnedKeys = Array.from(runningGroups.keys()).filter(
    (key) => !pinned.some((p) => pinKey(p) === key)
  );

  const isLeft = position === "left";
  const dividerClassName = isLeft ? "h-px w-8 bg-shell-border my-1" : "w-px h-8 bg-shell-border mx-1";

  return (
    <div
      data-testid="dock-variant-macos-dock"
      className={
        isLeft
          ? "fixed left-3 top-1/2 -translate-y-1/2 flex flex-col items-center gap-1.5 py-3 rounded-2xl z-[9999] select-none"
          : "fixed bottom-3 left-1/2 -translate-x-1/2 flex items-center gap-1.5 px-3 rounded-2xl z-[9999] select-none"
      }
      style={{
        [isLeft ? "width" : "height"]: "var(--spacing-dock-h)",
        padding: "var(--spacing-dock-padding)",
        backgroundColor: "var(--color-dock-bg)",
        border: "1px solid var(--color-dock-border)",
        boxShadow: "var(--shadow-dock)",
      }}
    >
      <button
        onClick={onLaunchpadOpen}
        className="flex items-center justify-center w-10 h-10 rounded-lg bg-shell-surface hover:bg-shell-surface-active transition-all hover:scale-110"
        aria-label="Launchpad"
        title="Launchpad"
      >
        <svg width="18" height="18" viewBox="0 0 16 16" className="text-shell-text" fill="currentColor">
          <rect x="1" y="1" width="5" height="5" rx="1" />
          <rect x="10" y="1" width="5" height="5" rx="1" />
          <rect x="1" y="10" width="5" height="5" rx="1" />
          <rect x="10" y="10" width="5" height="5" rx="1" />
        </svg>
      </button>

      <div className={dividerClassName} />

      {pinned.map((appId) => {
        const targetId = pinnedAppId(appId);
        // For pinned apps, find the running group that matches (targetId, location)
        // Since we don't have location in the pin, we check if any running window matches
        const runningKey = Array.from(runningGroups.keys()).find((k) => k.startsWith(`${targetId}|`));
        const isRunning = !!runningKey;
        return (
          <DockIcon
            key={appId}
            appId={appId}
            isRunning={isRunning}
            onClick={() => onAppClick(appId, runningKey ? runningKey.split("|")[1] : undefined)}
            size={iconSize}
          />
        );
      })}

      {runningNotPinnedKeys.length > 0 && <div className={dividerClassName} />}

      {runningNotPinnedKeys.map((key) => {
        const parts = key.split("|");
        const appId = parts[0] ?? "";
        const location = parts[1];
        return (
          <DockIcon
            key={key}
            appId={appId}
            isRunning={true}
            onClick={() => onAppClick(appId, location)}
            size={iconSize}
          />
        );
      })}
    </div>
  );
}
