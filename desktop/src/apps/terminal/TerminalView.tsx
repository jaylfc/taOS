import { useEffect, useRef, useState } from "react";
import { Dialog, PillButton } from "@/components/look";
import { hostLabel, type Target } from "./types";
import { useTerminalSession, type TerminalStatus } from "./useTerminalSession";

const WORDS: Record<Exclude<TerminalStatus, "refused">, string> = { connecting: "Connecting...", open: "Open", ended: "Connection closed" };

export function TerminalView({ target, onClose, onAgain }: {
  target: Target;
  onClose: () => void;
  /** Not given for a shortcut: its ticket works once. */
  onAgain?: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [asking, setAsking] = useState(false);
  const status = useTerminalSession(box, target);
  const over = status === "ended" || status === "refused";
  // the question was about this connection, not about the next one
  useEffect(() => { if (over) setAsking(false); }, [over]);
  const name = target.mode === "ssh" ? hostLabel(target) : target.mode === "local" ? "Local shell" : "Shortcut";
  const words = status === "connecting" && target.mode === "shortcut" ? "Connecting to shortcut..."
    : status !== "refused" ? WORDS[status]
    : target.mode === "shortcut" ? "Could not connect. Open the shortcut again."
    : "Could not connect. Only an administrator can open a terminal, and the controller must be reachable.";

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex shrink-0 items-center gap-2 px-4 py-2.5">
        <div className="min-w-0 flex-1">
          <h2 className="m-0 truncate text-sm font-semibold text-shell-text" title={name}>{name}</h2>
          {status !== "refused" && <p role="status" className="m-0 text-[13px] text-shell-text/70">{words}</p>}
        </div>
        {over && onAgain && <PillButton variant="primary" onClick={onAgain}>Connect again</PillButton>}
        {over ? <PillButton onClick={onClose}>Close</PillButton> : <PillButton danger onClick={() => setAsking(true)}>Disconnect</PillButton>}
      </header>
      {status === "refused" && <p role="status" className="m-0 shrink-0 px-4 pb-2 text-[13px] text-shell-danger">{words}</p>}
      {/* no scrolling here: the terminal takes the room there is and scrolls itself */}
      <div className="min-h-0 flex-1 overflow-hidden px-3 pb-2"><div ref={box} className="h-full w-full" /></div>
      {asking && !over && (
        <Dialog title="Disconnect?" onClose={() => setAsking(false)} actions={
          <>
            <PillButton onClick={() => setAsking(false)}>Cancel</PillButton>
            <PillButton variant="primary" onClick={onClose}>Disconnect</PillButton>
          </>
        }>
          <p className="m-0 text-sm text-shell-text/80">What still runs in {target.mode === "ssh" ? name : "this terminal"} may stop.</p>
        </Dialog>
      )}
    </div>
  );
}
