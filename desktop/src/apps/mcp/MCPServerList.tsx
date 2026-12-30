import { Plug, ShoppingBag, Loader2, AlertCircle } from "lucide-react";
import { SideList, useMenu } from "@/components/look";
import { cn } from "@/lib/utils";
import { STATUS_LABEL, STATUS_ORDER, type MCPServer, type ServerAction, type ServerStatus } from "./types";

const DOT: Record<ServerStatus, string> = {
  running: "bg-[var(--color-shell-hue-green)]",
  stopped: "bg-shell-text/30",
  failed: "bg-shell-danger",
};

const RING = "outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent";

function rowMenu(
  server: MCPServer,
  busy: boolean,
  onOpen: () => void,
  onAction: (action: ServerAction) => void,
  onUninstall: () => void,
) {
  const running = server.status === "running";
  return [
    { label: "Open", action: onOpen },
    { label: running ? "Stop" : "Start", action: () => onAction(running ? "stop" : "start"), disabled: busy },
    { label: "Restart", action: () => onAction("restart"), disabled: busy },
    { label: "Uninstall", action: onUninstall, disabled: busy },
  ];
}

function ServerRow({
  server,
  busy,
  selected,
  onSelect,
  onAction,
  onUninstall,
}: {
  server: MCPServer;
  busy: boolean;
  selected: boolean;
  onSelect: () => void;
  onAction: (action: ServerAction) => void;
  onUninstall: () => void;
}) {
  const menu = useMenu(() => rowMenu(server, busy, onSelect, onAction, onUninstall));
  return (
    <li className="relative" {...menu.bind}>
      <button
        type="button"
        aria-label={`${server.name}, ${STATUS_LABEL[server.status]}`}
        aria-current={selected ? "true" : undefined}
        onClick={onSelect}
        className={cn("flex w-full min-w-0 items-center gap-3 rounded-[14px] px-2.5 py-2.5 text-left", selected ? "bg-accent-soft" : "hover:bg-shell-surface-hover", RING)}
      >
        <div className="relative flex size-[38px] shrink-0 items-center justify-center rounded-full bg-shell-surface-active text-shell-text/70">
          <Plug size={18} aria-hidden="true" />
          <span className={cn("absolute -bottom-0.5 -right-0.5 size-3 rounded-full border-2 border-shell-bg-deep", DOT[server.status])} aria-hidden="true" />
        </div>
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="truncate text-sm font-semibold">{server.name}</span>
          <span className="truncate text-[13px] text-shell-text/70">{STATUS_LABEL[server.status]} · {server.transport}</span>
        </span>
      </button>
      {menu.node}
    </li>
  );
}

export function MCPServerList({
  servers,
  actionsDisabled,
  loading,
  error,
  query,
  onQuery,
  selectedId,
  onSelect,
  onAction,
  onUninstall,
  onOpenStore,
  onRetry,
}: {
  servers: MCPServer[];
  actionsDisabled: boolean;
  loading: boolean;
  error: string | null;
  query: string;
  onQuery: (q: string) => void;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onAction: (id: string, action: ServerAction) => void;
  onUninstall: (id: string) => void;
  onOpenStore: () => void;
  onRetry: () => void;
}) {
  const q = query.trim().toLowerCase();
  const shown = q ? servers.filter((s) => `${s.name} ${s.description ?? ""} ${s.transport}`.toLowerCase().includes(q)) : servers;
  const groups = STATUS_ORDER.map((status) => ({ status, items: shown.filter((s) => s.status === status) })).filter((g) => g.items.length > 0);

  return (
    <SideList
      title="MCP servers"
      query={query}
      onQueryChange={onQuery}
      searchLabel="Search MCP servers"
      searchPlaceholder="Search"
      actionIcon={ShoppingBag}
      actionLabel="Browse MCP servers in Store"
      onAction={onOpenStore}
    >
      {loading && servers.length === 0 && (
        <div className="flex items-center justify-center gap-2 py-8 text-sm text-shell-text/70" aria-busy="true" aria-label="Loading MCP servers">
          <Loader2 size={18} className="animate-spin" aria-hidden="true" />
          <span>Loading servers...</span>
        </div>
      )}
      {error && servers.length === 0 && (
        <div className="flex flex-col items-start gap-2 px-2.5 py-4">
          <div className="flex items-start gap-2 text-shell-danger">
            <AlertCircle size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
            <p role="alert" className="m-0 text-sm">{error}</p>
          </div>
          <button type="button" onClick={onRetry} className={cn("h-9 rounded-full bg-shell-surface-active px-4 text-[13px] font-semibold max-md:h-11", RING)}>
            Try again
          </button>
        </div>
      )}
      {!loading && !error && servers.length === 0 && (
        <div className="flex flex-col items-start gap-2 px-2.5 py-4">
          <p className="m-0 text-sm font-semibold">No MCP servers installed</p>
          <p className="m-0 text-[13px] text-shell-text/70">Install an MCP server from the Store to connect tools.</p>
          <button type="button" onClick={onOpenStore} className={cn("inline-flex h-9 items-center gap-2 rounded-full bg-accent px-4 text-[13px] font-semibold text-on-accent max-md:h-11", RING)}>
            <ShoppingBag size={14} aria-hidden="true" />
            Browse MCP servers in Store
          </button>
        </div>
      )}
      {!loading && servers.length > 0 && shown.length === 0 && (
        <p className="m-0 px-2.5 py-3 text-[13px] text-shell-text/70">No server matches.</p>
      )}
      {groups.map((g) => (
        <div key={g.status} className="flex flex-col gap-0.5">
          <p className="m-0 px-2.5 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-[0.06em] text-shell-text/60">{STATUS_LABEL[g.status]}</p>
          <ul className="m-0 flex list-none flex-col gap-0.5 p-0" aria-label={`${STATUS_LABEL[g.status]} servers`}>
            {g.items.map((s) => (
              <ServerRow key={s.id} server={s} busy={actionsDisabled} selected={s.id === selectedId} onSelect={() => onSelect(s.id)} onAction={(action) => onAction(s.id, action)} onUninstall={() => onUninstall(s.id)} />
            ))}
          </ul>
        </div>
      ))}
    </SideList>
  );
}
