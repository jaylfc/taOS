import { useState, useCallback, useEffect } from "react";
import { TopBar } from "@/components/TopBar";
import { Desktop } from "@/components/Desktop";
import { Dock } from "@/components/Dock";
import { ParticlesWallpaper } from "@/components/ParticlesWallpaper";
import { WallpaperTextOverlay } from "@/components/WallpaperTextOverlay";
import { Launchpad } from "@/components/Launchpad";
import { SearchPalette } from "@/components/SearchPalette";
import { ShortcutProvider, useShortcut } from "@/hooks/use-shortcut-registry";
import { useSessionPersistence } from "@/hooks/use-session-persistence";
import { useDeviceMode } from "@/hooks/use-device-mode";
import { useMobileControl } from "@/hooks/use-desktop-control";
import { useIsPwa } from "@/hooks/use-is-pwa";
import { useLayoutStore } from "@/stores/layout-store";
import { useThemeStore, restoreActiveTheme, installWebkitRepaintGuards } from "@/stores/theme-store";
import { useOnAuthReady } from "@/hooks/use-on-auth-ready";
import { useAuthReadyStore } from "@/stores/auth-ready-store";
import { usePushClickHandler } from "@/hooks/use-push-click";
import { useProcessStore } from "@/stores/process-store";
import { useDockStore } from "@/stores/dock-store";
import { getApp, pinnedAppId, pinnedLaunchProps } from "@/registry/app-registry";
import { MobileDock, useMobileDockMetrics } from "@/components/mobile/MobileDock";
import { CardSwitcher } from "@/components/mobile/CardSwitcher";
import { MobileTopBar, MOBILE_TOP_BAR_HEIGHT } from "@/components/mobile/MobileTopBar";
import { MobileAppWindow } from "@/components/mobile/MobileAppWindow";
import { MobileHomePages } from "@/components/mobile/MobileHomePages";
import { LoginGate } from "@/components/LoginGate";
import { LoginScreen } from "@/components/LoginScreen";
import { NotificationToasts } from "@/components/NotificationToast";
import { NotificationCentre } from "@/components/NotificationCentre";
import { useNotificationStore } from "@/stores/notification-store";
import { useServerNotifications } from "@/hooks/use-server-notifications";
import { useEventStream } from "@/hooks/use-event-stream";
import { usePerfAutoDetect } from "@/lib/use-perf-autodetect";
import { TaosAssistantPanel } from "@/components/TaosAssistantPanel";
import { useTaosAgentStore } from "@/stores/taos-agent-store";
import { InstallPromptBanner } from "@/shell/InstallPromptBanner";
import { EffectsLayer } from "@/theme/effects/EffectsLayer";
import { SafetyFloor } from "@/components/SafetyFloor";
import { withCsrf, getCsrfToken } from "@/lib/csrf";
import { useLockOnScreenOff } from "@/shell/useLockOnScreenOff";
import { useHomeKey } from "@/hooks/use-home-key";
import { useSwitcherKey } from "@/hooks/use-switcher-key";
import { installShellLinks } from "@/lib/shell-links";
import { primeDeviceClass } from "@/lib/mobile-shell";

interface SystemShortcutsProps {
  toggleSearch: () => void;
  toggleLaunchpad: () => void;
  toggleAssistant: () => void;
}

function SystemShortcuts({ toggleSearch, toggleLaunchpad, toggleAssistant }: SystemShortcutsProps) {
  const windows = useProcessStore((s) => s.windows);
  const closeWindow = useProcessStore((s) => s.closeWindow);
  const minimizeWindow = useProcessStore((s) => s.minimizeWindow);
  const maximizeWindow = useProcessStore((s) => s.maximizeWindow);
  const focusWindow = useProcessStore((s) => s.focusWindow);
  const openWindow = useProcessStore((s) => s.openWindow);
  const pinned = useDockStore((s) => s.pinned);

  const getFocusedId = useCallback(() => {
    const sorted = [...windows]
      .filter((w) => !w.minimized)
      .sort((a, b) => b.zIndex - a.zIndex);
    return sorted[0]?.id ?? null;
  }, [windows]);

  const closeFocused = useCallback(() => {
    const id = getFocusedId();
    if (id) closeWindow(id);
  }, [getFocusedId, closeWindow]);

  const minimizeFocused = useCallback(() => {
    const id = getFocusedId();
    if (id) minimizeWindow(id);
  }, [getFocusedId, minimizeWindow]);

  const maximizeFocused = useCallback(() => {
    const id = getFocusedId();
    if (id) maximizeWindow(id);
  }, [getFocusedId, maximizeWindow]);

  const cycleNext = useCallback(() => {
    const visible = [...windows].filter((w) => !w.minimized).sort((a, b) => b.zIndex - a.zIndex);
    if (visible.length < 2) return;
    const next = visible[1]; if (next) focusWindow(next.id);
  }, [windows, focusWindow]);

  const cyclePrev = useCallback(() => {
    const visible = [...windows].filter((w) => !w.minimized).sort((a, b) => a.zIndex - b.zIndex);
    if (visible.length < 2) return;
    const prev = visible[0]; if (prev) focusWindow(prev.id);
  }, [windows, focusWindow]);

  useShortcut("Ctrl+Space", toggleSearch, "Toggle search palette", "system");
  useShortcut("Ctrl+l", toggleLaunchpad, "Toggle launchpad", "system");
  useShortcut("Ctrl+/", toggleAssistant, "Toggle taOS Agent", "system");
  useShortcut("Ctrl+w", closeFocused, "Close focused window", "system");
  useShortcut("Ctrl+m", minimizeFocused, "Minimize focused window", "system");
  useShortcut("Ctrl+f", maximizeFocused, "Maximize/restore focused window", "system");
  useShortcut("Ctrl+Tab", cycleNext, "Cycle to next window", "system");
  useShortcut("Ctrl+Shift+Tab", cyclePrev, "Cycle to previous window", "system");

  // Ctrl+1 through Ctrl+9 — open/focus Nth pinned dock app
  const openPinned = useCallback((n: number) => {
    const pinId = pinned[n];
    if (!pinId) return;
    const targetId = pinnedAppId(pinId);
    const app = getApp(targetId);
    if (app) {
      openWindow(targetId, app.defaultSize, pinnedLaunchProps(pinId));
    }
  }, [pinned, openWindow]);

  useShortcut("Ctrl+1", useCallback(() => openPinned(0), [openPinned]), "Open pinned app 1", "system");
  useShortcut("Ctrl+2", useCallback(() => openPinned(1), [openPinned]), "Open pinned app 2", "system");
  useShortcut("Ctrl+3", useCallback(() => openPinned(2), [openPinned]), "Open pinned app 3", "system");
  useShortcut("Ctrl+4", useCallback(() => openPinned(3), [openPinned]), "Open pinned app 4", "system");
  useShortcut("Ctrl+5", useCallback(() => openPinned(4), [openPinned]), "Open pinned app 5", "system");
  useShortcut("Ctrl+6", useCallback(() => openPinned(5), [openPinned]), "Open pinned app 6", "system");
  useShortcut("Ctrl+7", useCallback(() => openPinned(6), [openPinned]), "Open pinned app 7", "system");
  useShortcut("Ctrl+8", useCallback(() => openPinned(7), [openPinned]), "Open pinned app 8", "system");
  useShortcut("Ctrl+9", useCallback(() => openPinned(8), [openPinned]), "Open pinned app 9", "system");

  // Ctrl+Shift+K — emergency kill switch: stops all running agents
  const addNotification = useNotificationStore((s) => s.addNotification);

  const killAllAgents = useCallback(async () => {
    if (!getCsrfToken()) {
      addNotification({
        source: "system",
        title: "Kill switch blocked",
        body: "CSRF token missing — refresh the page and try again.",
        level: "error",
      });
      return;
    }
    try {
      const resp = await fetch("/api/agents/bulk/stop", {
        method: "POST",
        credentials: "include",
        headers: withCsrf({ method: "POST" })!.headers,
      });
      if (!resp.ok) {
        throw new Error(`Server returned ${resp.status}`);
      }
      const body: any = await resp.json().catch(() => ({}));
      const results: Record<string, any> = body.results || {};
      const forceResults: Record<string, any> = body.force_kill_results || {};
      const failures = [
        ...Object.entries(results).filter(([, r]) => !r.success),
        ...Object.entries(forceResults).filter(([, r]) => !r.force_killed),
      ];
      if (failures.length > 0) {
        addNotification({
          source: "system",
          title: "Kill switch partial failure",
          body: `${failures.length} agent(s) failed to stop.`,
          level: "warning",
        });
      } else {
        window.dispatchEvent(new CustomEvent("taos:agents-changed"));
        addNotification({
          source: "system",
          title: "Agents stopped",
          body: "Emergency kill switch activated — all agents stopped.",
          level: "success",
        });
      }
    } catch (err) {
      addNotification({
        source: "system",
        title: "Kill switch failed",
        body: `Could not stop agents: ${err instanceof Error ? err.message : "unknown error"}`,
        level: "error",
      });
    }
  }, [addNotification]);
  useShortcut("Ctrl+Shift+K", killAllAgents, "Stop all agents", "system");

  return null;
}

export function App() {
  // Auto-launch on mobile/PWA — skip the login screen
  const isPwa = useIsPwa();
  const isTouchDevice = typeof window !== "undefined" && (
    "ontouchstart" in window || navigator.maxTouchPoints > 0
  );
  const [launched, setLaunched] = useState(isPwa || isTouchDevice);
  const [isFullscreen, setIsFullscreen] = useState(isPwa);
  const fullscreenOnLaunch = useLayoutStore((s) => s.fullscreenOnLaunch);
  const [launchpadOpen, setLaunchpadOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [cardSwitcherOpen, setCardSwitcherOpen] = useState(false);
  const [activeWindowId, setActiveWindowId] = useState<string | null>(null);

  const mode = useDeviceMode();
  const wallpaperImage = useThemeStore((s) => s.wallpaperImage);
  const wallpaperMobileImage = useThemeStore((s) => s.wallpaperMobileImage);
  const wallpaperFallback = useThemeStore((s) => s.wallpaperFallback);
  const wallpaperLightImage = useThemeStore((s) => s.wallpaperLightImage);
  const wallpaperLightMobileImage = useThemeStore((s) => s.wallpaperLightMobileImage);
  const wallpaperLightFallback = useThemeStore((s) => s.wallpaperLightFallback);
  const scheme = useThemeStore((s) => s.scheme);
  const wallpaperKind = useThemeStore((s) => s.wallpaperKind);
  const wallpaperComponent = useThemeStore((s) => s.wallpaperComponent);
  const wallpaperOverlayText = useThemeStore((s) => s.wallpaperOverlayText);
  const showOverlayText = useThemeStore((s) => s.showOverlayText);
  const reduceEffects = useThemeStore((s) => s.reduceEffects);
  const wallpaperFit = useThemeStore((s) => s.wallpaperFit);
  const isAnimatedWallpaper = wallpaperKind === "animated";
  const useLightWallpaper = scheme === "light" && !!wallpaperLightImage;
  const effWallpaperImage = useLightWallpaper ? wallpaperLightImage : wallpaperImage;
  const effWallpaperMobile = useLightWallpaper ? wallpaperLightMobileImage : wallpaperMobileImage;
  const effWallpaperFallback = useLightWallpaper ? wallpaperLightFallback : wallpaperFallback;
  const windows = useProcessStore((s) => s.windows);
  const openWindow = useProcessStore((s) => s.openWindow);
  const removeWindow = useProcessStore((s) => s.removeWindow);
  const minimizeWindow = useProcessStore((s) => s.minimizeWindow);

  // Browser-mode flag: when on mobile but not in PWA, apply browser-safe
  // layout that accounts for Safari's dynamic URL bar + share/tab bars
  const isBrowserMobile = mode !== "desktop" && !isPwa;
  const { height: mobileDockHeight } = useMobileDockMetrics(isBrowserMobile);

  // On the handset, the power key locks: see useLockOnScreenOff.
  useLockOnScreenOff();

  const activeWindow = windows.find((w) => w.id === activeWindowId);

  // Clear activeWindowId if the window was closed externally
  useEffect(() => {
    if (activeWindowId && !windows.find((w) => w.id === activeWindowId)) {
      setActiveWindowId(null);
    }
  }, [activeWindowId, windows]);

  const toggleLaunchpad = useCallback(() => setLaunchpadOpen((v) => !v), []);
  const toggleSearch = useCallback(() => setSearchOpen((v) => !v), []);
  const toggleAssistant = useCallback(() => useTaosAgentStore.getState().togglePanel(), []);

  // Listen for launchpad open event from context menu
  useEffect(() => {
    const handler = () => setLaunchpadOpen(true);
    window.addEventListener("open-launchpad", handler);
    return () => window.removeEventListener("open-launchpad", handler);
  }, []);

  // Surface a window opened programmatically from inside an app (e.g. an agent
  // shortcut launching a terminal/browser). On mobile a window is only visible
  // when it is the active window, so callers dispatch this with the new window
  // id; on desktop the window manager already renders it, so this just focuses.
  useEffect(() => {
    const handler = (e: Event) => {
      // Validate the event's detail shape at runtime rather than trusting a cast.
      const detail = (e as CustomEvent<unknown>).detail;
      const wid =
        detail && typeof (detail as { windowId?: unknown }).windowId === "string"
          ? (detail as { windowId: string }).windowId
          : null;
      if (wid) setActiveWindowId(wid);
    };
    window.addEventListener("taos:activate-window", handler);
    return () => window.removeEventListener("taos:activate-window", handler);
  }, [setActiveWindowId]);

  useSessionPersistence();

  usePushClickHandler(openWindow);

  // First-run GPU auto-detect: probe the frame rate once and enable Reduce
  // effects on a struggling device, so low-end hardware is smooth out of the
  // box (#58). An explicit user choice is always honored and never overridden.
  usePerfAutoDetect();

  // Sync the persistent backend notification feed into the bell (desktop and
  // mobile both render NotificationCentre under this component), and open the
  // persistent SSE connection for real-time OS updates (the primary push
  // channel; useServerNotifications falls back to polling).
  //
  // Both are gated on auth readiness, the same flag LoginGate publishes for
  // the session-scoped restore effects below (#1601/#1603): this component
  // mounts as a sibling of LoginGate, before its /auth/status check resolves,
  // so ungated they fired GET /api/notifications and EventSource
  // /api/events/stream against a logged-out session and 401'd, and stayed
  // open across a logout. Gating on `ready` means neither request happens
  // until signed in, both connect once authenticated, and both tear down
  // cleanly on logout (tsk-jbr7cm).
  const authReady = useAuthReadyStore((s) => s.ready);
  useServerNotifications(authReady);
  useEventStream(authReady);

  // WebKit blanks backdrop-filter surfaces when the tab is hidden then shown
  // again (switching back into taOS); re-composite them on return. Not
  // auth-gated: it only installs a visibility listener, no per-user fetch.
  useEffect(() => {
    installWebkitRepaintGuards();
  }, []);

  // Re-apply the persisted active theme once authenticated, so a reload keeps
  // the user's chosen theme app-wide (not only when Settings is opened).
  //
  // SystemShortcuts mounts as a sibling of LoginGate, before LoginGate's own
  // /auth/status check resolves, so firing this on bare mount races the auth
  // check: right after a logout there is no session cookie yet, the fetch
  // inside restoreActiveTheme 401s, and — since this used to run once on
  // mount — it was never retried once the user logged back in (#1601).
  // useOnAuthReady defers it until auth is confirmed and re-runs it on a
  // later re-login.
  useOnAuthReady(() => {
    void restoreActiveTheme();
    // Saved layout preference (Settings > Desktop & Dock), so a fresh browser
    // honours "Browser fullscreen at launch" before the user clicks Launch.
    void useLayoutStore.getState().syncFromServer();
    // Learn once whether this is a taOSmobile handset, so app opens can go to
    // the device shell as their own windows (lib/mobile-shell).
    void primeDeviceClass();
  });

  // Apply reduce-effects / performance mode (#58) as a root attribute so the CSS
  // in tokens.css can strip blur, big shadows and continuous animations on
  // low-end devices. Reactive so the Settings toggle takes effect immediately.
  useEffect(() => {
    const root = document.documentElement;
    if (reduceEffects) root.setAttribute("data-perf", "reduced");
    else root.removeAttribute("data-perf");
  }, [reduceEffects]);

  // Welcome notification — shown once per install, gated on a
  // localStorage flag so reload / refresh / re-mount don't replay it.
  // Users can re-trigger by clearing the flag from devtools.
  useEffect(() => {
    const WELCOME_FLAG = "taos.welcome.shown";
    if (typeof window === "undefined") return;
    if (window.localStorage.getItem(WELCOME_FLAG)) return;
    useNotificationStore.getState().addNotification({
      source: "system",
      title: "Welcome to taOS",
      body: "Click the bell to see notifications from your agents",
      level: "info",
    });
    window.localStorage.setItem(WELCOME_FLAG, "1");
  }, []);

  // Track fullscreen state for the "Return to fullscreen" pill
  useEffect(() => {
    const handler = () => setIsFullscreen(!!document.fullscreenElement);
    document.addEventListener("fullscreenchange", handler);
    return () => document.removeEventListener("fullscreenchange", handler);
  }, []);

  // Mobile handlers
  const handleMobileHome = useCallback(() => {
    setActiveWindowId(null);
    setCardSwitcherOpen(false);
    setSearchOpen(false);
    setLaunchpadOpen(false);
  }, []);
  // The handset nav bar's home button: the open app goes to the background
  // (it stays in the switcher), the home screen shows.
  useHomeKey(mode !== "desktop", handleMobileHome);
  // The nav bar's switcher button: open it (F14 while open keeps it open).
  const handleSwitcherKey = useCallback(() => setCardSwitcherOpen(true), []);
  useSwitcherKey(mode !== "desktop", handleSwitcherKey);
  // On the handset, links apps open in a new window go to Firefox.
  useEffect(() => {
    installShellLinks();
  }, []);

  const handleSelectApp = useCallback((windowId: string) => {
    setActiveWindowId(windowId);
    setCardSwitcherOpen(false);
  }, []);

  const handleMobileOpenApp = useCallback((appId: string) => {
    // openWindow focuses an already-open window itself (returning its id), and
    // on a taOSmobile handset hands the open to the device shell first -- so
    // do not short-circuit an existing window here.
    const app = getApp(appId);
    if (app) {
      const wid = openWindow(appId, app.defaultSize);
      setActiveWindowId(wid || null);
    }
    setCardSwitcherOpen(false);
    setSearchOpen(false);
  }, [openWindow]);

  const handleMobileClose = useCallback(() => {
    if (activeWindowId) {
      // Remove, do not just mark closing: MobileAppWindow has no close
      // animation to finish it, so the app would stay in the switcher.
      removeWindow(activeWindowId);
      setActiveWindowId(null);
    }
  }, [activeWindowId, removeWindow]);

  const handleMobileMinimise = useCallback(() => {
    if (activeWindowId) {
      minimizeWindow(activeWindowId);
      setActiveWindowId(null);
    }
  }, [activeWindowId, minimizeWindow]);

  // Agent window control (window.taosDesktop, taos:window) for the phone
  // layout, which never mounts <Desktop/> and so never got its receiver.
  useMobileControl({ setActive: setActiveWindowId }, mode !== "desktop");

  if (mode === "desktop") {
    return (
      <ShortcutProvider>
        <SystemShortcuts toggleSearch={toggleSearch} toggleLaunchpad={toggleLaunchpad} toggleAssistant={toggleAssistant} />
        <LoginGate>
          {!launched && <LoginScreen onLaunch={() => setLaunched(true)} />}
          {launched && !isFullscreen && fullscreenOnLaunch && (
            <button
              onClick={() => document.documentElement.requestFullscreen().catch(() => {})}
              className="fixed top-2 left-1/2 -translate-x-1/2 z-[9998] px-4 py-1.5 rounded-full bg-accent/90 text-white text-xs font-medium shadow-lg hover:bg-accent transition-colors"
              aria-label="Return to fullscreen"
            >
              Return to fullscreen
            </button>
          )}
          {/* Keep the entrance zoom (scale-95 -> none animates), but do NOT
              retain a transform once launched: a `transform` on this ancestor
              (even scale(1)) makes a containing block for every position:fixed
              descendant, which pins the dock to the top and renders context
              menus in the wrong corner. Steady state must be transform-free. */}
          <div className={`transition-all duration-500 ${launched ? "opacity-100" : "opacity-0 scale-95"}`}>
            <div className="h-screen w-screen flex flex-col overflow-hidden bg-shell-bg text-shell-text">
              <EffectsLayer />
              <TopBar onSearchOpen={toggleSearch} onAssistantOpen={toggleAssistant} />
              <Desktop />
              <Dock onLaunchpadOpen={toggleLaunchpad} />
              <Launchpad open={launchpadOpen} onClose={() => setLaunchpadOpen(false)} onOpenApp={(wid) => setActiveWindowId(wid)} />
              <SearchPalette open={searchOpen} onClose={() => setSearchOpen(false)} onOpenApp={(wid) => setActiveWindowId(wid)} />
              <NotificationToasts />
              <NotificationCentre />
              <TaosAssistantPanel />
              <SafetyFloor />
            </div>
          </div>
        </LoginGate>
      </ShortcutProvider>
    );
  }

  // Mobile/Tablet layout — wrap in LoginGate so a stale or missing
  // session prompts the user to sign in instead of rendering apps with
  // empty data. The LoginScreen splash is intentionally still skipped
  // (mobile auto-launches), but the auth check itself is required.
  return (
    <ShortcutProvider>
      <SystemShortcuts toggleSearch={toggleSearch} toggleLaunchpad={toggleLaunchpad} toggleAssistant={toggleAssistant} />
      <LoginGate>
    <div className={`taos-wallpaper taos-mobile-root relative h-screen w-screen flex flex-col text-shell-text${isBrowserMobile ? " taos-browser" : ""}`} data-wallpaper-fit={wallpaperFit || undefined} style={{ backgroundColor: effWallpaperFallback, ["--wallpaper-desktop" as never]: isAnimatedWallpaper ? "none" : effWallpaperImage, ["--wallpaper-mobile" as never]: isAnimatedWallpaper ? "none" : effWallpaperMobile }}>
      {isAnimatedWallpaper && !reduceEffects && wallpaperComponent === "particles" && <ParticlesWallpaper />}
      {showOverlayText && wallpaperOverlayText && <WallpaperTextOverlay text={wallpaperOverlayText} />}
      <EffectsLayer />
      {/* Install banner — shown in browser mode, hidden in PWA */}
      {isBrowserMobile && <InstallPromptBanner />}
      <div className={`relative z-[1] flex-1 flex flex-col overflow-hidden transition-all duration-500 ${launched ? "opacity-100 scale-100" : "opacity-0 scale-95"}`}>
        <MobileTopBar
          onSearch={() => { setCardSwitcherOpen(false); setLaunchpadOpen(false); setSearchOpen((v) => !v); }}
        />
        {/* Main content area */}
        <div className="flex-1 relative overflow-hidden">
          {/* Home pages — always mounted so widgets never re-initialise on return */}
          <div style={{ position: "absolute", inset: 0, display: activeWindowId && activeWindow ? "none" : "flex", flexDirection: "column" }}>
            <MobileHomePages onOpenApp={handleMobileOpenApp} />
          </div>
          {/* App window — mounted only while open */}
          {activeWindowId && activeWindow && (
            <div style={{ position: "absolute", inset: 0 }}>
              <MobileAppWindow
                appId={activeWindow.appId}
                windowId={activeWindowId}
                props={activeWindow.props}
                launchNonce={activeWindow.launchNonce}
                onClose={handleMobileClose}
                onMinimise={handleMobileMinimise}
              />
            </div>
          )}
        </div>
      </div>
      {/* Dock — outside the transition container so it's never clipped */}
      <MobileDock
        onOpenApp={handleMobileOpenApp}
        onToggleSwitcher={() => setCardSwitcherOpen((v) => !v)}
        onOpenLaunchpad={() => { setCardSwitcherOpen(false); setSearchOpen(false); setLaunchpadOpen((v) => !v); }}
        activeAppId={activeWindow?.appId ?? null}
        isBrowserMobile={isBrowserMobile}
      />
      <CardSwitcher
        open={cardSwitcherOpen}
        onClose={() => setCardSwitcherOpen(false)}
        onSelectApp={handleSelectApp}
        onLaunchpad={() => {
          setCardSwitcherOpen(false);
          setLaunchpadOpen(true);
        }}
      />
      <Launchpad
        open={launchpadOpen}
        onClose={() => setLaunchpadOpen(false)}
        onOpenApp={(wid) => setActiveWindowId(wid)}
        insets={{ top: MOBILE_TOP_BAR_HEIGHT, bottom: mobileDockHeight }}
      />
      <SearchPalette open={searchOpen} onClose={() => setSearchOpen(false)} onOpenApp={(wid) => setActiveWindowId(wid)} />
      <NotificationToasts topInset={MOBILE_TOP_BAR_HEIGHT} />
      <NotificationCentre />
      <TaosAssistantPanel />
      <SafetyFloor />
    </div>
      </LoginGate>
    </ShortcutProvider>
  );
}
