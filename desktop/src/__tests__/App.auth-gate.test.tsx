import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, act } from "@testing-library/react";
import { useAuthReadyStore } from "@/stores/auth-ready-store";
import { useNotificationStore } from "@/stores/notification-store";

// ---------------------------------------------------------------------------
// The app shell must not touch the authenticated backend before LoginGate
// confirms a session. Today useServerNotifications() and useEventStream() run
// unconditionally in App(), so an unauthenticated load (or the moment right
// after a logout) fires GET /api/notifications and opens EventSource
// /api/events/stream, both of which 401. This test renders the REAL App with
// the REAL LoginGate and the REAL hooks, stubbing only the network edge
// (fetch + EventSource) and the heavy shell children whose own fetches are
// irrelevant here.
// ---------------------------------------------------------------------------

// --- network edge -----------------------------------------------------------

const fetchCalls: string[] = [];
const esUrls: string[] = [];
const locationAssigns: string[] = [];
let esCloses = 0;

class FakeEventSource {
  static CLOSED = 2;
  readyState = 0;
  onopen: (() => void) | null = null;
  onmessage: ((msg: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  private listeners = new Map<string, Set<() => void>>();
  constructor(public url: string) {
    esUrls.push(url);
  }
  addEventListener(type: string, fn: () => void) {
    if (!this.listeners.has(type)) this.listeners.set(type, new Set());
    this.listeners.get(type)!.add(fn);
  }
  removeEventListener(type: string, fn: () => void) {
    this.listeners.get(type)?.delete(fn);
  }
  close() {
    esCloses++;
    this.readyState = 2;
  }
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(() => {
  fetchCalls.length = 0;
  esUrls.length = 0;
  esCloses = 0;
  // LoginGate writes a sessionStorage redirect-guard once it hands off to
  // /auth/login; a vitest retry reuses the jsdom session, so clear it or the
  // guard suppresses the second handoff (same reason LoginGate.test.tsx
  // clears it).
  sessionStorage.clear();
  useAuthReadyStore.setState({ ready: false });
  useNotificationStore.setState({ notifications: [], centreOpen: false });
  vi.stubGlobal("EventSource", FakeEventSource);
  // LoginGate hands an unauthenticated visitor to the server login page via
  // window.location.assign; jsdom cannot navigate, so stub the method (same
  // pattern as LoginGate.test.tsx) and record the handoff instead.
  locationAssigns.length = 0;
  Object.defineProperty(window, "location", {
    configurable: true,
    value: {
      ...window.location,
      pathname: "/desktop/",
      search: "",
      assign: (url: string) => {
        locationAssigns.push(url);
      },
    },
  });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    fetchCalls.push(url);
    if (url === "/auth/status") {
      // Not signed in: LoginGate settles on the login phase.
      return jsonResponse({ configured: true, authenticated: false });
    }
    if (url === "/api/notifications") return jsonResponse([]);
    return jsonResponse({});
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

// --- heavy shell children: stubbed, their fetches are out of scope ----------

vi.mock("@/components/Desktop", () => ({ Desktop: () => null }));
vi.mock("@/components/Dock", () => ({ Dock: () => null }));
vi.mock("@/components/TopBar", () => ({ TopBar: () => null }));
vi.mock("@/components/Launchpad", () => ({ Launchpad: () => null }));
vi.mock("@/components/SearchPalette", () => ({ SearchPalette: () => null }));
vi.mock("@/components/ParticlesWallpaper", () => ({ ParticlesWallpaper: () => null }));
vi.mock("@/components/WallpaperTextOverlay", () => ({ WallpaperTextOverlay: () => null }));
vi.mock("@/components/NotificationCentre", () => ({ NotificationCentre: () => null }));
vi.mock("@/components/NotificationToast", () => ({ NotificationToasts: () => null }));
vi.mock("@/components/TaosAssistantPanel", () => ({ TaosAssistantPanel: () => null }));
vi.mock("@/components/SafetyFloor", () => ({ SafetyFloor: () => null }));
vi.mock("@/components/LoginScreen", () => ({ LoginScreen: () => null }));
vi.mock("@/components/mobile/MobileDock", () => ({
  MobileDock: () => null,
  useMobileDockMetrics: () => ({ paddingBottom: "0px", height: "0px" }),
}));
vi.mock("@/components/mobile/CardSwitcher", () => ({ CardSwitcher: () => null }));
vi.mock("@/components/mobile/MobileTopBar", () => ({
  MobileTopBar: () => null,
  MOBILE_TOP_BAR_HEIGHT: "0px",
}));
vi.mock("@/components/mobile/MobileAppWindow", () => ({ MobileAppWindow: () => null }));
vi.mock("@/components/mobile/MobileHomePages", () => ({ MobileHomePages: () => null }));
vi.mock("@/theme/effects/EffectsLayer", () => ({ EffectsLayer: () => null }));
vi.mock("@/hooks/use-session-persistence", () => ({ useSessionPersistence: () => {} }));
vi.mock("@/lib/use-perf-autodetect", () => ({ usePerfAutoDetect: () => {} }));
vi.mock("@/lib/shell-links", () => ({ installShellLinks: () => {} }));
vi.mock("@/lib/mobile-shell", () => ({ primeDeviceClass: () => {} }));
vi.mock("@/stores/theme-store", async () => {
  const { create } = await import("zustand");
  const useThemeStore = create(() => ({
    wallpaperImage: null,
    wallpaperMobileImage: null,
    wallpaperFallback: null,
    wallpaperLightImage: null,
    wallpaperLightMobileImage: null,
    wallpaperLightFallback: null,
    scheme: "dark",
    wallpaperKind: "static",
    wallpaperComponent: "none",
    wallpaperOverlayText: null,
    showOverlayText: false,
    reduceEffects: false,
    wallpaperFit: null,
    structure: null,
  }));
  return {
    useThemeStore,
    restoreActiveTheme: vi.fn(),
    installWebkitRepaintGuards: vi.fn(),
  };
});

import { App } from "@/App";

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });
}

function notifFetches(): number {
  return fetchCalls.filter((u) => u.startsWith("/api/notifications")).length;
}

function eventStreamOpens(): number {
  return esUrls.filter((u) => u.startsWith("/api/events/stream")).length;
}

describe("App auth gate (tsk-jbr7cm)", () => {
  it("does not call /api/notifications or open /api/events/stream while unauthenticated", async () => {
    render(<App />);
    await flush();
    // LoginGate resolved to the login phase and handed off to the server
    // sign-in page (not ready).
    expect(useAuthReadyStore.getState().ready).toBe(false);
    expect(locationAssigns.some((u) => u.startsWith("/auth/login"))).toBe(true);
    expect(notifFetches()).toBe(0);
    expect(eventStreamOpens()).toBe(0);
  });

  it("connects both once authenticated", async () => {
    render(<App />);
    await flush();
    expect(notifFetches()).toBe(0);

    act(() => {
      useAuthReadyStore.setState({ ready: true });
    });
    await flush();

    expect(notifFetches()).toBe(1);
    expect(eventStreamOpens()).toBe(1);
  });

  it("stops cleanly on logout: closes the event stream and stops the poll", async () => {
    vi.useFakeTimers();
    render(<App />);
    await flush();

    act(() => {
      useAuthReadyStore.setState({ ready: true });
    });
    await flush();
    expect(eventStreamOpens()).toBe(1);
    const opensBeforeLogout = eventStreamOpens();

    act(() => {
      useAuthReadyStore.setState({ ready: false }); // logout
    });
    await flush();

    // The SSE connection closed, and no further notification fetches happen
    // (the poll is torn down, not merely idle).
    expect(esCloses).toBeGreaterThanOrEqual(opensBeforeLogout);
    const afterLogout = fetchCalls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(240_000);
    });
    expect(fetchCalls.length).toBe(afterLogout);
  });
});