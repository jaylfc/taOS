import * as icons from "lucide-react";
import { useMobileHomeStore } from "@/stores/mobile-home-store";
import { useProcessStore } from "@/stores/process-store";
import { useLookStore } from "@/stores/look-store";
import { Glass } from "@/components/glass/Glass";
import { getApp } from "@/registry/app-registry";
import { appRuntime } from "@/lib/app-runtime";
import { AppTypeBadge } from "@/components/AppTypeBadge";
import { useIsSquareViewport } from "@/hooks/use-is-square-viewport";

interface Props {
  onOpenApp: (appId: string) => void;
  onToggleSwitcher: () => void;
  onOpenLaunchpad: () => void;
  activeAppId: string | null;
  /** True when running in mobile Safari/Chrome (not installed as a PWA). */
  isBrowserMobile?: boolean;
  /** Not there while a text field is in use: the open app takes the room. */
  hidden?: boolean;
}

function resolveIcon(iconName: string): icons.LucideIcon {
  const key = iconName
    .split("-")
    .map((s) => s.charAt(0).toUpperCase() + s.slice(1))
    .join("") as keyof typeof icons;
  return (icons[key] as icons.LucideIcon) ?? icons.HelpCircle;
}

// Dock geometry in one place, so overlays that must stop at the dock's top
// edge (Launchpad, toasts) use the same numbers the dock renders with.
// Classic height = paddingTop + 44px button row + paddingBottom.
// Glass height = paddingTop + 66px bar + paddingBottom.
const DOCK_PADDING_TOP = 6;
const DOCK_ROW_HEIGHT = 44;
const DOCK_GLASS_HEIGHT = 66;

export function useMobileDockMetrics(isBrowserMobile = false) {
  const isSquareViewport = useIsSquareViewport();
  const look = useLookStore((s) => s.look);
  const browserGap = isSquareViewport ? 12 : 54;
  const dockBaseGap = isBrowserMobile ? browserGap : 12;
  const barHeight = look === "glass" ? DOCK_GLASS_HEIGHT : DOCK_ROW_HEIGHT;
  return {
    paddingBottom: `calc(env(safe-area-inset-bottom, 0px) + ${dockBaseGap}px)`,
    height: `calc(env(safe-area-inset-bottom, 0px) + ${DOCK_PADDING_TOP + barHeight + dockBaseGap}px)`,
  };
}

export function MobileDock({ onOpenApp, onToggleSwitcher, onOpenLaunchpad, activeAppId, isBrowserMobile = false, hidden = false }: Props) {
  const dockApps = useMobileHomeStore((s) => s.dockApps);
  const windows = useProcessStore((s) => s.windows);
  const look = useLookStore((s) => s.look);
  const { paddingBottom: dockPaddingBottom } = useMobileDockMetrics(isBrowserMobile);

  const buttons = (
    <>
      {/* Launchpad / All Apps button */}
      <button
        onClick={onOpenLaunchpad}
        aria-label="All Apps"
        style={{
          width: 44,
          height: 44,
          borderRadius: 12,
          background: "linear-gradient(135deg, rgba(60,65,78,0.85), rgba(35,38,48,0.9))",
          border: "1px solid rgba(255,255,255,0.1)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          cursor: "pointer",
          padding: 0,
        }}
      >
        <icons.LayoutGrid size={20} style={{ color: "rgba(255,255,255,0.8)" }} />
      </button>

      {dockApps.map((appId) => {
        const app = getApp(appId);
        if (!app) return null;

        const Icon = resolveIcon(app.icon);
        const isActive = appId === activeAppId;
        const isRunning = windows.some((w) => w.appId === appId);

        return (
          <div key={appId} style={{ position: "relative", display: "flex", flexDirection: "column", alignItems: "center" }}>
            <button
              onClick={() => onOpenApp(appId)}
              aria-label={`Open ${app.name}`}
              style={{
                position: "relative",
                width: 44,
                height: 44,
                borderRadius: 12,
                background: "linear-gradient(135deg, rgba(60,65,78,0.85), rgba(35,38,48,0.9))",
                border: "1px solid rgba(255,255,255,0.1)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                cursor: "pointer",
                padding: 0,
              }}
            >
              <Icon size={22} style={{ color: "rgba(255,255,255,0.8)" }} />
              <AppTypeBadge runtime={appRuntime(app)} size="md" />
            </button>

            {isActive && (
              <div
                style={{
                  position: "absolute",
                  bottom: -6,
                  left: "50%",
                  transform: "translateX(-50%)",
                  width: 4,
                  height: 4,
                  borderRadius: "50%",
                  background: look === "glass" ? "var(--color-shell-text)" : "rgba(255,255,255,0.7)",
                }}
              />
            )}

            {!isActive && isRunning && (
              <div
                style={{
                  position: "absolute",
                  bottom: -6,
                  left: "50%",
                  transform: "translateX(-50%)",
                  width: 3,
                  height: 3,
                  borderRadius: "50%",
                  background: look === "glass" ? "var(--color-shell-text-tertiary)" : "rgba(255,255,255,0.3)",
                }}
              />
            )}
          </div>
        );
      })}

      <div
        style={{
          width: 1,
          height: 28,
          background: look === "glass" ? "var(--color-shell-border)" : "rgba(255,255,255,0.15)",
          margin: "0 6px",
          flexShrink: 0,
        }}
      />

      <button
        onClick={onToggleSwitcher}
        aria-label="App Switcher"
        style={{
          width: 44,
          height: 44,
          borderRadius: 12,
          background: look === "glass" ? "var(--color-shell-subtle)" : "rgba(255,255,255,0.06)",
          border: look === "glass" ? "1px solid var(--color-shell-border)" : "1px solid rgba(255,255,255,0.1)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          cursor: "pointer",
          padding: 0,
        }}
      >
        <icons.Layers size={20} style={{ color: look === "glass" ? "var(--color-shell-text)" : "rgba(255,255,255,0.7)" }} />
      </button>
    </>
  );

  if (look === "glass") {
    return (
      <div
        role="toolbar"
        aria-label="Dock"
        className="shrink-0"
        style={{
          display: hidden ? "none" : "flex",
          alignItems: "center",
          justifyContent: "center",
          paddingTop: DOCK_PADDING_TOP,
          paddingBottom: dockPaddingBottom,
          paddingLeft: 12,
          paddingRight: 12,
        }}
      >
        <Glass
          radius={28}
          over="wallpaper"
          style={{
            width: "100%",
            height: DOCK_GLASS_HEIGHT,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-evenly",
            padding: "0 8px",
          }}
        >
          {buttons}
        </Glass>
      </div>
    );
  }

  return (
    <div
      role="toolbar"
      aria-label="Dock"
      className="shrink-0"
      style={{
        display: hidden ? "none" : "flex",
        alignItems: "center",
        justifyContent: "center",
        gap: 8,
        paddingTop: DOCK_PADDING_TOP,
        paddingBottom: dockPaddingBottom,
      }}
    >
      {buttons}
    </div>
  );
}
