import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import fs from "fs";
import path from "path";
import React from "react";

// Store mocks: capture openWindow calls, expose a mutable openWindow spy.
// vi.hoisted runs before the vi.mock factories (which are hoisted to the top).
const { openWindowSpy } = vi.hoisted(() => ({ openWindowSpy: vi.fn(() => "win-1") }));
vi.mock("@/stores/process-store", () => ({
  useProcessStore: Object.assign(
    (sel: (s: { openWindow: typeof openWindowSpy }) => unknown) => sel({ openWindow: openWindowSpy }),
    { getState: () => ({ openWindow: openWindowSpy }) },
  ),
}));
vi.mock("@/stores/notification-store", () => ({
  useNotificationStore: { getState: () => ({ addNotification: vi.fn() }) },
}));

import {
  pickTerminalShortcut,
  launchAgentShortcut,
  fetchDesktopStatus,
  desktopSessionExists,
  openDesktopSession,
  type AgentShortcutLike,
  type DesktopStatus,
} from "../agent-actions";
import { AgentActions } from "./AgentActions";

const TUI: AgentShortcutLike = { idx: 0, kind: "tui", label: "Kilo TUI", icon: "tui" };
const CONTAINER: AgentShortcutLike = { idx: 1, kind: "container-terminal", label: "Shell", icon: "terminal" };
const DASHBOARD: AgentShortcutLike = { idx: 2, kind: "dashboard", label: "Dash", icon: "dashboard" };

function jsonResponse(body: unknown, ok = true, status = 200): Response {
  return {
    ok,
    status,
    json: async () => body,
  } as unknown as Response;
}

beforeEach(() => {
  vi.restoreAllMocks();
  openWindowSpy.mockClear();
});

/* ------------------------------------------------------------------ */
/*  pickTerminalShortcut: TUI wins over container terminal            */
/* ------------------------------------------------------------------ */

describe("pickTerminalShortcut", () => {
  it("prefers a TUI shortcut over a container terminal", () => {
    expect(pickTerminalShortcut([CONTAINER, TUI, DASHBOARD])).toBe(TUI);
  });
  it("falls back to the container terminal when there is no TUI", () => {
    expect(pickTerminalShortcut([CONTAINER, DASHBOARD])).toBe(CONTAINER);
  });
  it("returns undefined when the agent has no terminal shortcut", () => {
    expect(pickTerminalShortcut([DASHBOARD])).toBeUndefined();
    expect(pickTerminalShortcut([])).toBeUndefined();
  });
});

/* ------------------------------------------------------------------ */
/*  desktopSessionExists: honest desktop detection                    */
/* ------------------------------------------------------------------ */

describe("desktopSessionExists", () => {
  it("is true when the desktop state is not not_installed", () => {
    for (const state of ["installed", "starting", "running", "stopped", "error"] as const) {
      expect(desktopSessionExists({ agent_name: "kilo", state, running: false })).toBe(true);
    }
  });
  it("is false when no desktop is installed", () => {
    expect(desktopSessionExists({ agent_name: "kilo", state: "not_installed", running: false })).toBe(false);
  });
  it("is false for a null status (fetch failed or 403)", () => {
    expect(desktopSessionExists(null)).toBe(false);
  });
});

describe("fetchDesktopStatus", () => {
  it("returns the parsed status on a 200", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ agent_name: "kilo", state: "running", running: true })));
    const status = await fetchDesktopStatus("kilo");
    expect(status).toEqual({ agent_name: "kilo", state: "running", running: true });
  });
  it("returns null on a non-ok response (403/404)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ error: "forbidden" }, false, 403)));
    expect(await fetchDesktopStatus("kilo")).toBeNull();
  });
});

/* ------------------------------------------------------------------ */
/*  openDesktopSession: ensure the session is running                 */
/* ------------------------------------------------------------------ */

describe("openDesktopSession", () => {
  it("starts the desktop and reports the fresh VNC password", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url.includes("/desktop/start")) return jsonResponse({ agent_name: "kilo", state: "running", vnc_password: "pw-1" });
      throw new Error(`unexpected fetch ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const result = await openDesktopSession("kilo");
    expect(result.ok).toBe(true);
    expect(result.vncPassword).toBe("pw-1");
    expect(fetchMock).toHaveBeenCalledWith("/api/agents/kilo/desktop/start", expect.objectContaining({ method: "POST" }));
  });
  it("reports failure when start is refused", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ error: "install it first" }, false, 409)));
    const result = await openDesktopSession("kilo");
    expect(result.ok).toBe(false);
    expect(result.error).toBeTruthy();
  });
});

/* ------------------------------------------------------------------ */
/*  launchAgentShortcut: TUI/container launch through the real path   */
/* ------------------------------------------------------------------ */

describe("launchAgentShortcut", () => {
  it("opens the terminal window with the derived ws/ticket target", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if ((init?.method ?? "GET") === "POST" && url.includes("/launch")) {
        return jsonResponse({ redirect_url: "http://worker.test/redeem?t=tok-123" });
      }
      // the redeem GET
      return jsonResponse({}, true, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    await launchAgentShortcut("kilo", TUI, { isMobile: false });

    // The launch POST carries the shortcut idx.
    const launchCall = fetchMock.mock.calls.find(
      ([url, init]) => (init?.method ?? "GET") === "POST" && String(url).includes("/launch"),
    );
    expect(launchCall).toBeTruthy();
    expect(String(launchCall![0])).toContain("/api/agents/kilo/shortcuts/0/launch");

    // A terminal window was opened with the derived ticket + ws url.
    expect(openWindowSpy).toHaveBeenCalled();
    const [appId, , props] = openWindowSpy.mock.calls[0];
    expect(appId).toBe("terminal");
    expect(props).toMatchObject({ shortcut: { ticket: "tok-123" } });
    expect((props as { shortcut: { wsUrl: string } }).shortcut.wsUrl).toContain("/shortcut/terminal/kilo/0");
  });

  it("opens a browser window for a dashboard shortcut", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ redirect_url: "https://dash.test/" })));
    await launchAgentShortcut("kilo", DASHBOARD, { isMobile: false });
    expect(openWindowSpy).toHaveBeenCalled();
    expect(openWindowSpy.mock.calls[0][0]).toBe("browser");
  });

  it("does not open a phantom window in the standalone chat PWA (defect B)", async () => {
    // chat-main.tsx mounts ChatStandalone inside AppShell; neither renders a
    // window host, so openWindow() there creates a window nothing can show.
    // The standalone surface must deep-link to the desktop shell instead.
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ redirect_url: "http://worker.test/redeem?t=tok-777" })));
    // jsdom cannot navigate; swap in a plain location object so the product's
    // `window.location.href = target` lands as a data property we can assert.
    const originalLocation = window.location;
    const fakeLocation: { href: string } = { href: "" };
    Object.defineProperty(window, "location", {
      configurable: true,
      writable: true,
      value: fakeLocation,
    });
    const { setStandaloneChatHost } = await import("@/lib/standalone-chat");
    setStandaloneChatHost(true);
    try {
      await launchAgentShortcut("kilo", TUI, { isMobile: false, standaloneChatHost: true });
      expect(openWindowSpy).not.toHaveBeenCalled();
      expect(fakeLocation.href).toContain("/desktop");
      expect(fakeLocation.href).toContain("app=terminal");
    } finally {
      setStandaloneChatHost(false);
      Object.defineProperty(window, "location", {
        configurable: true,
        writable: true,
        value: originalLocation,
      });
    }
  });

  it("still opens a window in the full shell when standaloneChatHost is unset (defect B guard)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ redirect_url: "http://worker.test/redeem?t=tok-778" })));
    await launchAgentShortcut("kilo", TUI, { isMobile: false });
    expect(openWindowSpy).toHaveBeenCalled();
    expect(openWindowSpy.mock.calls[0][0]).toBe("terminal");
  });
});

/* ------------------------------------------------------------------ */
/*  AgentActions: the shared chat header component                    */
/* ------------------------------------------------------------------ */

function renderAgentActions(props: Partial<React.ComponentProps<typeof AgentActions>> = {}) {
  const defaults: React.ComponentProps<typeof AgentActions> = {
    agentSlug: "kilo",
    shortcuts: [TUI],
    desktopStatus: null,
    ...props,
  };
  return render(<AgentActions {...defaults} />);
}

describe("AgentActions", () => {
  it("shows Open terminal for an agent with a terminal shortcut", () => {
    renderAgentActions({ shortcuts: [TUI] });
    expect(screen.getByRole("button", { name: /open terminal/i })).toBeTruthy();
  });

  it("hides Open terminal when the agent has no terminal shortcut", () => {
    renderAgentActions({ shortcuts: [DASHBOARD] });
    expect(screen.queryByRole("button", { name: /open terminal/i })).toBeNull();
  });

  it("hides Open desktop when no desktop session exists", () => {
    renderAgentActions({ shortcuts: [TUI], desktopStatus: null });
    expect(screen.queryByRole("button", { name: /open desktop/i })).toBeNull();
  });

  it("shows Open desktop when a desktop session exists", () => {
    renderAgentActions({
      shortcuts: [TUI],
      desktopStatus: { agent_name: "kilo", state: "running", running: true } as DesktopStatus,
    });
    expect(screen.getByRole("button", { name: /open desktop/i })).toBeTruthy();
  });

  it("clicking Open terminal launches the TUI shortcut", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if ((init?.method ?? "GET") === "POST" && url.includes("/launch")) {
        return jsonResponse({ redirect_url: "http://worker.test/redeem?t=tok-9" });
      }
      return jsonResponse({}, true, 200);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderAgentActions({ shortcuts: [TUI] });
    fireEvent.click(screen.getByRole("button", { name: /open terminal/i }));
    await waitFor(() => {
      const launchCall = fetchMock.mock.calls.find(
        ([url, init]) => (init?.method ?? "GET") === "POST" && String(url).includes("/launch"),
      );
      expect(launchCall).toBeTruthy();
    });
  });

  it("renders nothing when the agent has neither a terminal nor a desktop", () => {
    const { container } = renderAgentActions({ shortcuts: [], desktopStatus: null });
    expect(container.firstChild).toBeNull();
  });
});

/* ------------------------------------------------------------------ */
/*  Wiring guard: MessagesApp renders the actions in both layouts     */
/* ------------------------------------------------------------------ */

describe("chat header wiring", () => {
  const src = fs.readFileSync(path.resolve(__dirname, "../MessagesApp/index.tsx"), "utf-8");
  it("MessagesApp imports AgentActions", () => {
    expect(src).toMatch(/import\s*\{[^}]*AgentActions[^}]*\}\s*from\s*"\.\.\/chat\/AgentActions"/);
  });
  it("MessagesApp renders AgentActions in the detail nav (desktop chat header)", () => {
    expect(src).toContain("detailActions=");
    expect(src).toMatch(/<AgentActions/);
  });
  it("MessagesApp renders AgentActions in the mobile in-pane header", () => {
    // The mobile header block and the AgentActions render must both exist.
    expect(src).toMatch(/isMobile && selectedChannel/);
    const mobileHeader = src.indexOf("Back to chats");
    const actions = src.indexOf("<AgentActions");
    expect(mobileHeader).toBeGreaterThan(-1);
    expect(actions).toBeGreaterThan(-1);
  });
});