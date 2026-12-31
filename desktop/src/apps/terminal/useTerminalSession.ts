import { useEffect, useRef, useState, type RefObject } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import { useThemeStore } from "@/stores/theme-store";
import { buildXtermTheme } from "./theme";
import { hostLabel, type Target } from "./types";

/** refused: it ended without ever having been open. */
export type TerminalStatus = "connecting" | "open" | "ended" | "refused";

const FONT = "'JetBrains Mono', 'Fira Code', 'MesloLGS NF', 'Hack Nerd Font', 'Cascadia Code', 'SF Mono', monospace";

/** Runs one connection in *container* as long as *target* is the same object. */
export function useTerminalSession(container: RefObject<HTMLDivElement | null>, target: Target | null): TerminalStatus {
  const [status, setStatus] = useState<TerminalStatus>("connecting");
  const term = useRef<Terminal | null>(null);

  // the terminal follows the theme while it runs
  const themeId = useThemeStore((s) => s.activeThemeId);
  const activePalette = useThemeStore((s) => s.activePalette);
  const scheme = useThemeStore((s) => s.scheme);
  useEffect(() => {
    if (term.current) term.current.options.theme = buildXtermTheme();
  }, [themeId, activePalette, scheme]);

  useEffect(() => {
    if (!target) return;
    setStatus("connecting");
    let gone = false;
    let opened = false;
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(target.mode === "shortcut" ? target.wsUrl : `${proto}//${window.location.host}/ws/terminal`);
    const size = () => {
      const t = term.current;
      if (t && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "resize", cols: t.cols, rows: t.rows }));
    };

    let watch: ResizeObserver | undefined;
    // without it (tests, very old browsers) only the connection is made
    if (container.current && typeof ResizeObserver !== "undefined") {
      const t = new Terminal({
        theme: buildXtermTheme(), fontFamily: FONT, fontSize: 14, lineHeight: 1.2,
        cursorBlink: true, cursorStyle: "bar", allowProposedApi: true,
        // programs choose colours for a dark page: white on a light one could not be read
        minimumContrastRatio: 4.5,
      });
      const fit = new FitAddon();
      t.loadAddon(fit);
      t.loadAddon(new WebLinksAddon());
      t.open(container.current);
      fit.fit();
      term.current = t;
      if (target.mode === "ssh") t.writeln(`\x1b[36mConnecting to ${hostLabel(target)}...\x1b[0m`);
      t.onData((data) => {
        if (ws.readyState === WebSocket.OPEN) ws.send(data);
      });
      watch = new ResizeObserver(() => {
        try {
          fit.fit();
        } catch {
          // the window has no size while it is hidden
        }
        size();
      });
      watch.observe(container.current);
      t.focus();
    }

    ws.onopen = () => {
      opened = true;
      if (!gone) setStatus("open");
      if (target.mode === "shortcut") {
        ws.send(JSON.stringify({ type: "ticket", ticket: target.ticket }));
        return;
      }
      ws.send(JSON.stringify({ type: "connect", ...target }));
      size();
    };
    ws.onmessage = (event) => term.current?.write(event.data);
    ws.onclose = () => {
      if (gone) return;
      term.current?.writeln("\r\n\x1b[33mConnection closed.\x1b[0m");
      setStatus(opened ? "ended" : "refused");
    };

    return () => {
      gone = true;
      watch?.disconnect();
      ws.close();
      term.current?.dispose();
      term.current = null;
    };
  }, [container, target]);

  return status;
}
