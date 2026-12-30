import { Suspense, lazy, useMemo, useState } from "react";
import { X, Minus } from "lucide-react";
import { getApp } from "@/registry/app-registry";
import { InstallHelperPanel } from "../InstallHelperPanel";
import { WindowOwner } from "../window/owner";

interface Props {
  appId: string;
  windowId: string;
  /** The window's props, as WindowContent passes them on the desktop. */
  props?: Record<string, unknown>;
  launchNonce?: number;
  onClose: () => void;
  onMinimise: () => void;
}

export function MobileAppWindow({ appId, windowId, props, launchNonce = 0, onClose, onMinimise }: Props) {
  const app = getApp(appId);
  const [installOpen, setInstallOpen] = useState(false);
  const LazyComponent = useMemo(() => {
    if (!app) return null;
    return lazy(app.component);
  }, [app]);

  if (!app || !LazyComponent) return null;

  return (
    <div data-app-window="" className="flex flex-col h-full w-full">
      {/* Title bar */}
      <div
        className="flex items-center px-3 gap-2 shrink-0"
        style={{
          height: "32px",
          // the --set-bar-* values exist only under a colour set (colour-sets.css)
          background: "var(--set-bar-bg, rgba(28, 28, 31, 0.9))",
          borderBottom: "1px solid var(--set-bar-line, rgba(255,255,255,0.08))",
        }}
      >
        {/* Window controls */}
        <button
          onClick={onClose}
          aria-label="Close"
          className="flex items-center justify-center rounded-full shrink-0"
          style={{
            width: "18px",
            height: "18px",
            background: "rgba(255,80,80,0.3)",
            border: "1px solid rgba(255,80,80,0.3)",
          }}
        >
          <X size={10} style={{ color: "var(--set-bar-close, rgba(255,120,120,0.8))" }} />
        </button>

        <button
          onClick={onMinimise}
          aria-label="Minimise"
          className="flex items-center justify-center rounded-full shrink-0"
          style={{
            width: "18px",
            height: "18px",
            background: "rgba(255,200,50,0.2)",
            border: "1px solid rgba(255,200,50,0.3)",
          }}
        >
          <Minus size={10} style={{ color: "var(--set-bar-min, rgba(255,200,80,0.8))" }} />
        </button>

        {/* App name — centred */}
        <div
          className="flex-1 text-center text-xs font-medium"
          style={{ color: "var(--set-bar-text, rgba(255,255,255,0.6))" }}
        >
          {app.name}
        </div>

        {/* Right — Install (for pwa:true apps), else a spacer for balance. On
            mobile there is no desktop title bar, so this is where a PWA app is
            installed: it opens the standalone shell where the install prompt /
            Add to Home Screen guide lives. */}
        {app.pwa ? (
          <button
            onClick={() => setInstallOpen(true)}
            aria-label={`Install ${app.name} as app`}
            className="flex items-center justify-center shrink-0 active:opacity-60"
            style={{ width: "44px" }}
          >
            <svg
              width="15"
              height="15"
              viewBox="0 0 15 15"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              style={{ color: "var(--set-bar-text, rgba(255,255,255,0.6))" }}
            >
              <path d="M7.5 1.5v7M4.5 6l3 3 3-3" />
              <path d="M2.5 12.5h10" />
            </svg>
          </button>
        ) : (
          <div style={{ width: "44px" }} />
        )}
      </div>

      {installOpen && (
        <InstallHelperPanel
          appId={appId}
          appName={app.name}
          onClose={() => setInstallOpen(false)}
        />
      )}

      {/* App content. Use the theme bg token (graphite); a hardcoded
          rgba(15,15,35) here read as an indigo flash on the dark theme. */}
      <div
        className="flex-1 overflow-hidden"
        style={{ background: "var(--color-shell-bg)" }}
      >
        <Suspense
          fallback={
            <div className="flex items-center justify-center h-full text-white/30 text-sm">
              Loading...
            </div>
          }
        >
          <WindowOwner.Provider value={windowId}>
            <LazyComponent key={`${windowId}:${launchNonce}`} windowId={windowId} {...(props ?? {})} />
          </WindowOwner.Provider>
        </Suspense>
      </div>
    </div>
  );
}
