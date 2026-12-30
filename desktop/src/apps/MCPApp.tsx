import { useCallback, useEffect, useRef, useState } from "react";
import { useCompact } from "@/components/look";
import { useProcessStore } from "@/stores/process-store";
import { useNotificationStore } from "@/stores/notification-store";
import { getApp } from "@/registry/app-registry";
import { getServers, runServer, words } from "./mcp/api";
import { MCPServerList } from "./mcp/MCPServerList";
import { MCPServerDetail } from "./mcp/MCPServerDetail";
import type { MCPServer, ServerAction } from "./mcp/types";

const LOOK_AGAIN = 10_000;

export function MCPApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [servers, setServers] = useState<MCPServer[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [uninstalling, setUninstalling] = useState(false);
  const [busy, setBusy] = useState<{ id: string; action: ServerAction } | null>(null);
  const openWindow = useProcessStore((s) => s.openWindow);
  const addNotification = useNotificationStore((s) => s.addNotification);
  const asked = useRef(0);
  const shown = useRef(0);

  const load = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const now = await getServers();
      // an older answer must not undo what a newer one showed; a slow one still counts
      if (mine < shown.current) return;
      shown.current = mine;
      setServers(now);
      setError(null);
    } catch (e) {
      if (mine === asked.current) setError(words(e));
    }
    setLoading(false);
  }, []);

  /** After a change: what was asked before it is out of date. */
  function reload() {
    shown.current = asked.current + 1;
    void load();
  }

  // a server can stop by itself: look again while somebody can see it
  useEffect(() => {
    void load();
    const t = setInterval(() => { if (!document.hidden) void load(); }, LOOK_AGAIN);
    return () => clearInterval(t);
  }, [load]);

  const selected = servers.find((s) => s.id === selectedId) ?? null;
  const select = (id: string | null) => { setSelectedId(id); setUninstalling(false); };

  async function act(id: string, action: ServerAction) {
    if (busy) return;
    setBusy({ id, action });
    try {
      await runServer(id, action);
    } catch (e) {
      addNotification({ source: "mcp", title: servers.find((s) => s.id === id)?.name ?? id, body: words(e), level: "error" });
    }
    setBusy(null);
    reload();
  }

  function openStore() {
    const storeApp = getApp("store");
    if (storeApp) openWindow("store", storeApp.defaultSize);
  }

  const detail = selected && (
    <MCPServerDetail
      key={selected.id}
      server={selected}
      busy={busy?.id === selected.id ? busy.action : null}
      controlsDisabled={busy !== null}
      onAction={(action) => void act(selected.id, action)}
      onBack={compact ? () => select(null) : undefined}
      uninstalling={uninstalling}
      onUninstall={setUninstalling}
      onUninstalled={({ agents, secrets }) => {
        addNotification({
          source: "mcp", title: `Removed ${selected.name}`, level: "info",
          body: `${agents ? `${agents} agent${agents === 1 ? "" : "s"} lost access. ` : ""}${secrets} saved secret${secrets === 1 ? "" : "s"} deleted.`,
        });
        select(null);
        reload();
      }}
    />
  );

  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {(!compact || !selected) && (
        <MCPServerList
          servers={servers}
          actionsDisabled={busy !== null}
          loading={loading}
          error={error}
          query={query}
          onQuery={setQuery}
          selectedId={selectedId}
          onSelect={select}
          onAction={(id, action) => void act(id, action)}
          onUninstall={(id) => { setSelectedId(id); setUninstalling(true); }}
          onOpenStore={openStore}
          onRetry={() => { setLoading(true); setError(null); void load(); }}
        />
      )}
      {(!compact || selected) && (
        <main className="min-h-0 min-w-0 flex-1">
          {detail ?? (servers.length > 0 && (
            <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center">
              <p className="m-0 text-sm font-semibold">Choose a server</p>
              <p className="m-0 text-[13px] text-shell-text/70">Its details and settings open here.</p>
            </div>
          ))}
        </main>
      )}
    </div>
  );
}
