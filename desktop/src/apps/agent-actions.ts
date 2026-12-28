/**
 * Agent actions shared by the Agents app and the chat (desktop + mobile).
 *
 * The chat header and the Agents detail panel both need to (1) open an
 * agent's terminal (TUI preferred, container terminal as fallback) and
 * (2) reach the agent container's desktop session when one exists. The
 * launch logic here is the single source of truth: AgentsApp delegates to
 * launchAgentShortcut, and the chat's AgentActions component calls the same
 * helpers, so the two surfaces can never drift.
 *
 * Desktop note: the backend exposes install/start/stop/status for the agent
 * container desktop (tinyagentos/routes/agent_desktop.py). There is no
 * noVNC web endpoint in this repo yet, so "Open desktop" cannot put a remote
 * desktop in a window; it ensures the session is running and surfaces the
 * one-time VNC password through the notification centre instead.
 */
import type { AgentShortcut, ShortcutIcon } from "@/hooks/use-agent-shortcuts";
import { useProcessStore } from "@/stores/process-store";
import { getApp } from "@/registry/app-registry";
import { useNotificationStore } from "@/stores/notification-store";
import { deriveTerminalShortcutTarget } from "./shortcut-launch";
import { isStandaloneChatHost } from "@/lib/standalone-chat";

/** Structural subset of AgentShortcut the helpers read. */
export type AgentShortcutLike = Pick<AgentShortcut, "idx" | "kind" | "label"> & {
  icon?: ShortcutIcon;
};

/** Shape of GET /api/agents/{name}/desktop/status (null when unavailable). */
export interface DesktopStatus {
  agent_name: string;
  state: string;
  running: boolean | null;
}

/** A terminal shortcut is a TUI or a container terminal (never a dashboard). */
export function isTerminalShortcut(shortcut: AgentShortcutLike | undefined): boolean {
  return shortcut?.kind === "tui" || shortcut?.kind === "container-terminal";
}

/**
 * Pick the shortcut "Open terminal" should launch: the TUI when the agent has
 * one, otherwise its container terminal, otherwise undefined.
 */
export function pickTerminalShortcut(
  shortcuts: readonly AgentShortcutLike[],
): AgentShortcutLike | undefined {
  const tui = shortcuts.find((s) => s.kind === "tui");
  if (tui) return tui;
  return shortcuts.find((s) => s.kind === "container-terminal");
}

/**
 * App id the desktop shell opens for a shortcut kind. Terminal kinds share
 * the Terminal app; dashboards use the browser app.
 */
function desktopAppIdForShortcut(kind: string): string {
  if (kind === "dashboard") return "browser";
  return "terminal";
}

/**
 * Open an agent shortcut: dashboards go to the browser app, terminal kinds to
 * the Terminal app after redeeming the one-shot ticket so the PTY socket can
 * authenticate with the taos_shortcut cookie. Mirrors the Agents app's
 * original launch behaviour exactly.
 *
 * Standalone chat PWA (defect B): chat-main.tsx renders ChatStandalone with
 * NO window host, so openWindow() there would create a window nothing shows.
 * When the surface is the standalone chat (document marked by ChatStandalone,
 * or the caller passes standaloneChatHost), the launch deep-links to the
 * desktop shell (`/desktop?app=...`) instead -- the same cross-surface pattern
 * ChatStandalone's own tab switching uses. The redeem step is skipped there:
 * the desktop shell's own launch re-derives the target and redeems.
 */
export async function launchAgentShortcut(
  agentId: string,
  shortcut: AgentShortcutLike,
  opts: { isMobile: boolean; standaloneChatHost?: boolean },
): Promise<void> {
  const failed = (body: string) =>
    useNotificationStore.getState().addNotification({
      source: agentId,
      title: `Couldn't open ${shortcut.label}`,
      body,
      level: "error",
      icon: "terminal",
    });

  const standalone = opts.standaloneChatHost ?? isStandaloneChatHost();
  if (standalone) {
    const appId = desktopAppIdForShortcut(shortcut.kind);
    window.location.href = `/desktop?app=${encodeURIComponent(appId)}`;
    return;
  }

  const openWindow = useProcessStore.getState().openWindow;
  // On mobile a freshly opened window only shows once it's the active window
  // (App.tsx renders MobileAppWindow for activeWindowId). openWindow alone
  // leaves it invisible, so announce the new window id for activation.
  const surface = (wid: string | undefined) => {
    if (opts.isMobile && wid) {
      window.dispatchEvent(new CustomEvent("taos:activate-window", { detail: { windowId: wid } }));
    }
  };

  let res: Response;
  try {
    res = await fetch(
      `/api/agents/${encodeURIComponent(agentId)}/shortcuts/${shortcut.idx}/launch`,
      { method: "POST", headers: { Accept: "application/json" } },
    );
  } catch {
    failed("Couldn't reach the server.");
    return;
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status}).`;
    try {
      const e = await res.json();
      if (e?.detail || e?.error) detail = String(e.detail ?? e.error);
    } catch { /* keep generic detail */ }
    failed(detail);
    return;
  }

  let redirect_url: unknown;
  try {
    ({ redirect_url } = await res.json() as { redirect_url?: unknown });
  } catch {
    failed("Server returned an unexpected response.");
    return;
  }
  if (typeof redirect_url !== "string" || !redirect_url) {
    failed("Server response was missing a launch URL.");
    return;
  }

  const kind = shortcut.kind;
  if (kind === "dashboard") {
    const app = getApp("browser");
    if (app) surface(openWindow("browser", app.defaultSize, { initialUrl: redirect_url }));
  } else if (kind === "tui" || kind === "container-terminal") {
    const { ticket, wsUrl, redeemUrl } = deriveTerminalShortcutTarget(
      redirect_url,
      agentId,
      shortcut.idx,
      window.location.href,
    );
    // Establish the taos_shortcut session cookie before opening the PTY
    // socket. The WebSocket endpoint authenticates via that cookie, which
    // only GET /redeem sets; the 302 it returns sets the cookie regardless
    // of where the redirect points. Best-effort: a failure just means the
    // socket may fail to auth (the terminal surfaces its own connection
    // error), so we log rather than block: but log non-OK responses too,
    // not only rejected fetches (a 401/500 resolves and wouldn't hit .catch).
    try {
      const redeemRes = await fetch(redeemUrl, { credentials: "include" });
      if (!redeemRes.ok) {
        console.warn(`shortcut /redeem for ${agentId} returned ${redeemRes.status}`);
      }
    } catch (e) {
      console.warn(`shortcut /redeem failed for ${agentId}:`, e);
    }
    const app = getApp("terminal");
    if (app) surface(openWindow("terminal", app.defaultSize, { shortcut: { wsUrl, ticket } }));
  }
}

/**
 * Read the agent's desktop state. Returns null when the status is unavailable
 * (403 for a non-owner, 404, or a network error): callers treat null as
 * "no desktop session" and hide the action rather than guessing.
 */
export async function fetchDesktopStatus(agentId: string): Promise<DesktopStatus | null> {
  try {
    const res = await fetch(`/api/agents/${encodeURIComponent(agentId)}/desktop/status`, {
      headers: { Accept: "application/json" },
    });
    if (!res.ok) return null;
    const data = (await res.json()) as DesktopStatus;
    if (!data || typeof data.state !== "string") return null;
    return data;
  } catch {
    return null;
  }
}

/**
 * Whether the agent reports a desktop session at all. The backend tracks the
 * lifecycle in _desktop_state and defaults to not_installed; anything else
 * (installed, starting, running, stopping, stopped, error) means a desktop
 * exists and is worth offering.
 */
export function desktopSessionExists(status: DesktopStatus | null): boolean {
  if (!status) return false;
  return status.state !== "not_installed";
}

export interface DesktopOpenResult {
  ok: boolean;
  /** One-time VNC password when the session had to be started; never logged. */
  vncPassword?: string;
  error?: string;
}

/**
 * Make sure the agent's desktop session is running. The backend start endpoint
 * is idempotent (a running desktop answers 200 without a password) and refuses
 * states that are not installed/stopped/error with 409. The VNC password is
 * returned to the caller exactly once and must not be persisted or logged.
 */
export async function openDesktopSession(agentId: string): Promise<DesktopOpenResult> {
  try {
    const res = await fetch(`/api/agents/${encodeURIComponent(agentId)}/desktop/start`, {
      method: "POST",
      headers: { Accept: "application/json" },
    });
    let data: { state?: string; vnc_password?: string; error?: string } = {};
    try {
      data = await res.json();
    } catch { /* keep empty */ }
    if (!res.ok) {
      return { ok: false, error: data.error || `Request failed (${res.status}).` };
    }
    return { ok: true, vncPassword: data.vnc_password };
  } catch {
    return { ok: false, error: "Couldn't reach the server." };
  }
}