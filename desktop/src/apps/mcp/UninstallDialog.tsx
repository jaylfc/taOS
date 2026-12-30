import { useState } from "react";
import { Dialog, PillButton } from "@/components/look";
import { uninstallServer, words } from "./api";
import { scopeLabel, type Attachment, type MCPServer } from "./types";

export function UninstallDialog({ server, attachments, onClose, onDone }: {
  server: MCPServer;
  /** Null while it is not known who has access. */
  attachments: Attachment[] | null;
  onClose: () => void;
  onDone: (report: { agents: number; secrets: number }) => void;
}) {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // many use it, or nobody could say who does: a second look is worth it
  const mustType = !attachments || attachments.length >= 3;

  async function uninstall() {
    setBusy(true);
    setError(null);
    try {
      onDone(await uninstallServer(server.id));
    } catch (e) {
      setError(words(e));
      setBusy(false);
    }
  }

  return (
    <Dialog title={`Uninstall ${server.name}?`} onClose={onClose} busy={busy} actions={
      <>
        <PillButton onClick={onClose} disabled={busy}>Cancel</PillButton>
        <PillButton danger onClick={() => void uninstall()} disabled={busy || (mustType && typed.trim() !== server.id)}>{busy ? "Uninstalling..." : "Uninstall"}</PillButton>
      </>
    }>
      <p className="m-0 text-sm text-shell-text/85">The server stops, nobody has access to it any more, and the secret values saved for it are deleted. This cannot be undone.</p>
      {!attachments && <p className="m-0 text-sm text-shell-text/85">It is not known yet who uses it.</p>}
      {!!attachments?.length && (
        <p className="m-0 text-sm text-shell-text/85 [overflow-wrap:anywhere]">These lose their access: {attachments.map(scopeLabel).join(", ")}.</p>
      )}
      {mustType && (
        <label className="flex flex-col gap-1.5 text-[13px] text-shell-text/70">
          <span>Type <span className="font-mono font-semibold text-shell-text">{server.id}</span> to confirm</span>
          <input value={typed} onChange={(e) => setTyped(e.target.value)} autoCapitalize="none" spellCheck={false}
            className="h-9 rounded-xl bg-shell-surface-active px-3 font-mono text-sm text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:h-11 max-md:text-base" />
        </label>
      )}
      {error && <p role="alert" className="m-0 text-sm text-shell-danger">{error}</p>}
    </Dialog>
  );
}
