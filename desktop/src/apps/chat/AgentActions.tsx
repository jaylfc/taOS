import { useCallback, useState } from "react";
import { Monitor, Terminal } from "lucide-react";
import { Button } from "@/components/ui";
import { useNotificationStore } from "@/stores/notification-store";
import type { AgentShortcut } from "@/hooks/use-agent-shortcuts";
import {
  launchAgentShortcut,
  pickTerminalShortcut,
  desktopSessionExists,
  openDesktopSession,
  type DesktopStatus,
} from "../agent-actions";

/**
 * "Open terminal" / "Open desktop" actions for an agent, shared by the chat
 * header (desktop + mobile) and the chat pop-out. The terminal action opens
 * the agent's TUI, or its container terminal when it has no TUI; the desktop
 * action appears only when the agent reports a desktop session and makes sure
 * that session is running.
 *
 * The repo has no noVNC web endpoint yet, so the desktop action cannot put a
 * remote desktop in a window; it starts the session and surfaces the one-time
 * VNC password through the notification centre instead.
 */
export function AgentActions({
  agentSlug,
  shortcuts,
  desktopStatus,
  isMobile = false,
}: {
  agentSlug: string;
  shortcuts: AgentShortcut[];
  desktopStatus: DesktopStatus | null;
  isMobile?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const terminal = pickTerminalShortcut(shortcuts);
  const hasDesktop = desktopSessionExists(desktopStatus);

  const notify = useCallback(
    (title: string, body: string, level: "info" | "success" | "warning" | "error") =>
      useNotificationStore.getState().addNotification({ source: agentSlug, title, body, level }),
    [agentSlug],
  );

  const handleOpenTerminal = useCallback(() => {
    if (!terminal || busy) return;
    setBusy(true);
    void launchAgentShortcut(agentSlug, terminal, { isMobile }).finally(() => setBusy(false));
  }, [agentSlug, terminal, busy, isMobile]);

  const handleOpenDesktop = useCallback(async () => {
    if (!hasDesktop || busy) return;
    setBusy(true);
    try {
      const result = await openDesktopSession(agentSlug);
      if (result.ok) {
        if (result.vncPassword) {
          notify(
            "Desktop session started",
            `The VNC password is shown once; copy it now. ${result.vncPassword}`,
            "success",
          );
        } else {
          notify("Desktop session is running", "The agent desktop session is already running.", "info");
        }
      } else {
        notify("Couldn't open the desktop", result.error ?? "Request failed.", "error");
      }
    } finally {
      setBusy(false);
    }
  }, [agentSlug, hasDesktop, busy, notify]);

  if (!terminal && !hasDesktop) return null;

  return (
    <div className="flex items-center gap-1.5" data-testid="agent-actions">
      {terminal && (
        <Button
          variant="ghost"
          size="icon"
          className="h-9 w-9"
          aria-label="Open terminal"
          title="Open terminal"
          disabled={busy}
          onClick={handleOpenTerminal}
        >
          <Terminal size={16} aria-hidden="true" />
        </Button>
      )}
      {hasDesktop && (
        <Button
          variant="ghost"
          size="icon"
          className="h-9 w-9"
          aria-label="Open desktop"
          title="Open desktop"
          disabled={busy}
          onClick={() => void handleOpenDesktop()}
        >
          <Monitor size={16} aria-hidden="true" />
        </Button>
      )}
    </div>
  );
}