import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeft, Play, Plug, RotateCcw, Square, Trash2 } from "lucide-react";
import { GroupCard, PillButton, PillTabs, RoundButton } from "@/components/look";
import { cn } from "@/lib/utils";
import { getAttachments, getTools, words } from "./api";
import { MCPConfigPanel } from "./MCPConfigPanel";
import { MCPEnvPanel } from "./MCPEnvPanel";
import { MCPLogsPanel } from "./MCPLogsPanel";
import { MCPPermissionsPanel } from "./MCPPermissionsPanel";
import { MCPUsedByPanel } from "./MCPUsedByPanel";
import { UninstallDialog } from "./UninstallDialog";
import { STATUS_LABEL, type Attachment, type DetailTab, type MCPServer, type ServerAction } from "./types";

const TABS: { id: DetailTab; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "permissions", label: "Permissions" },
  { id: "env", label: "Env" },
  { id: "config", label: "Config" },
  { id: "logs", label: "Logs" },
  { id: "used-by", label: "Used by" },
];

const TONE: Record<MCPServer["status"], string> = {
  running: "text-[var(--color-shell-hue-green)]",
  failed: "text-shell-danger",
  stopped: "text-shell-text/70",
};

const when = (ts: number | null) =>
  ts ? new Date(ts * 1000).toLocaleString(undefined, { hour: "2-digit", minute: "2-digit", month: "short", day: "numeric" }) : "Never";

export function MCPServerDetail({ server, busy, controlsDisabled, onAction, onBack, uninstalling, onUninstall, onUninstalled }: {
  server: MCPServer;
  /** What the controller is doing with this server now. */
  busy: ServerAction | null;
  /** True while any server action is running. */
  controlsDisabled: boolean;
  onAction: (action: ServerAction) => void;
  /** Given on a phone, where this is a page of its own. */
  onBack?: () => void;
  uninstalling: boolean;
  onUninstall: (open: boolean) => void;
  onUninstalled: (report: { agents: number; secrets: number }) => void;
}) {
  const [tab, setTab] = useState<DetailTab>("overview");
  const [attachments, setAttachments] = useState<Attachment[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [tools, setTools] = useState(0);
  const asked = useRef(0);
  const running = server.status === "running";

  const loadAttachments = useCallback(() => {
    const mine = ++asked.current;
    setProblem(null);
    getAttachments(server.id).then(
      (a) => { if (mine === asked.current) setAttachments(a); },
      (e) => { if (mine === asked.current) { setAttachments(null); setProblem(words(e)); } },
    );
  }, [server.id]);
  useEffect(loadAttachments, [loadAttachments]);
  useEffect(() => {
    getTools(server.id).then((t) => setTools(t.length), () => {});
  }, [server.id]);

  const facts: [string, string][] = [
    ["Version", server.version || "Unknown"],
    ["Transport", server.transport],
    ["Access", problem ? "Unknown" : !attachments ? "Loading..." : attachments.length === 0 ? "Nobody yet" : `${attachments.length} ${attachments.length === 1 ? "entry" : "entries"}`],
    ...(tools ? [["Tools", String(tools)] as [string, string]] : []),
    ["Last started", when(server.lastStartedAt)],
    ...(server.pid ? [["Process", String(server.pid)] as [string, string]] : []),
    ...(!running && server.lastExitCode !== null ? [["Last exit code", String(server.lastExitCode)] as [string, string]] : []),
  ];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 flex-col gap-3 px-4 py-3">
        <div className="flex items-center gap-3">
          {onBack && <RoundButton icon={ChevronLeft} label="Back to MCP servers" onClick={onBack} />}
          <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-shell-surface-active text-shell-text/70 max-md:hidden"><Plug size={18} aria-hidden="true" /></span>
          <div className="min-w-0 flex-1">
            <h2 className="m-0 text-lg font-bold leading-6 [overflow-wrap:anywhere]">{server.name}</h2>
            <p className={cn("m-0 text-[13px] font-semibold", TONE[server.status])}>{STATUS_LABEL[server.status]}</p>
          </div>
        </div>
        <PillTabs label="Server sections" tabs={TABS} active={tab} onSelect={(id) => setTab(id as DetailTab)} />
      </div>

      <div className="min-h-0 flex-1 overflow-auto px-4 pb-4 pt-1">
        {tab === "overview" && (
          <div className="mx-auto flex w-full max-w-[720px] flex-col gap-4">
            <div className="flex flex-wrap gap-2">
              {running
                ? <PillButton icon={Square} onClick={() => onAction("stop")} disabled={controlsDisabled} accessibleName="Stop server">{busy === "stop" ? "Stopping..." : "Stop"}</PillButton>
                : <PillButton icon={Play} variant="primary" onClick={() => onAction("start")} disabled={controlsDisabled} accessibleName="Start server">{busy === "start" ? "Starting..." : "Start"}</PillButton>}
              <PillButton icon={RotateCcw} onClick={() => onAction("restart")} disabled={controlsDisabled} accessibleName="Restart server">{busy === "restart" ? "Restarting..." : "Restart"}</PillButton>
              <PillButton icon={Trash2} danger onClick={() => onUninstall(true)} disabled={controlsDisabled} accessibleName={`Uninstall ${server.name}`}>Uninstall</PillButton>
            </div>
            {server.description && <p className="m-0 text-sm text-shell-text/85 [overflow-wrap:anywhere]">{server.description}</p>}
            {server.lastError && (
              <div className="rounded-[20px] bg-shell-surface p-4">
                <p className="m-0 text-[13px] font-semibold text-shell-danger">Last error</p>
                <p className="m-0 mt-1 whitespace-pre-wrap font-mono text-[12px] text-shell-text/85 [overflow-wrap:anywhere]">{server.lastError}</p>
              </div>
            )}
            <GroupCard label="Server details">
              {facts.map(([label, value]) => (
                <div key={label} className="flex w-full min-w-0 flex-wrap items-baseline justify-between gap-x-4">
                  <span className="text-[13px] text-shell-text/70">{label}</span>
                  <span className="min-w-0 text-sm font-medium [overflow-wrap:anywhere]">{value}</span>
                </div>
              ))}
            </GroupCard>
          </div>
        )}
        {tab === "permissions" && <MCPPermissionsPanel serverId={server.id} attachments={attachments} problem={problem} onReload={loadAttachments} />}
        {tab === "env" && <MCPEnvPanel serverId={server.id} />}
        {tab === "config" && <MCPConfigPanel serverId={server.id} />}
        {tab === "logs" && <MCPLogsPanel serverId={server.id} running={running} />}
        {tab === "used-by" && <MCPUsedByPanel serverId={server.id} />}
      </div>

      {uninstalling && <UninstallDialog server={server} attachments={attachments} onClose={() => onUninstall(false)} onDone={onUninstalled} />}
    </div>
  );
}
