import { useState } from "react";
import "@xterm/xterm/css/xterm.css";
import { SshForm } from "./terminal/SshForm";
import { TerminalPicker } from "./terminal/TerminalPicker";
import { TerminalView } from "./terminal/TerminalView";
import { loadRecent, removeRecent, saveRecent, type ShortcutProp, type SshHost, type Target } from "./terminal/types";

type Page = { at: "picker" } | { at: "form"; start?: SshHost } | { at: "terminal"; target: Target };

export function TerminalApp({ windowId: _windowId, shortcut }: { windowId?: string; shortcut?: ShortcutProp }) {
  const [page, setPage] = useState<Page>(() => (shortcut ? { at: "terminal", target: { mode: "shortcut", ...shortcut } } : { at: "picker" }));
  const [recent, setRecent] = useState(loadRecent);
  const [query, setQuery] = useState("");
  const picker = () => setPage({ at: "picker" });

  return (
    <div className="h-full min-h-0 w-full overflow-hidden bg-shell-bg text-shell-text">
      {page.at === "picker" && (
        <TerminalPicker recent={recent} query={query} onQuery={setQuery}
          onLocal={() => setPage({ at: "terminal", target: { mode: "local" } })}
          onSsh={(start) => setPage({ at: "form", start })}
          onRemove={(h) => setRecent(removeRecent(h))} />
      )}
      {page.at === "form" && (
        <SshForm start={page.start} onBack={picker} onConnect={(host, password) => {
          setRecent(saveRecent(host));
          setPage({ at: "terminal", target: { mode: "ssh", ...host, password } });
        }} />
      )}
      {page.at === "terminal" && (
        <TerminalView target={page.target} onClose={picker}
          onAgain={page.target.mode === "shortcut" ? undefined : () => setPage({ at: "terminal", target: { ...page.target } })} />
      )}
    </div>
  );
}

export default TerminalApp;
