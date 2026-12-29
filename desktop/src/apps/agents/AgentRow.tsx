import { type ReactNode } from "react";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { ScrollText, Trash2, Server, Wrench, MessageSquare, RotateCw, Database, Play, Square, Pause } from "lucide-react";
import { LatestVersion } from "@/lib/framework-api";
import { resolveAgentEmoji } from "@/lib/agent-emoji";
import { Button, Card } from "@/components/ui";
import { StatusIndicator, IdentityTile, FrameworkPill, MetricChip, PausedChip, IndicatorRow, DiskChip } from "./row-parts";
import { machineLabel, useComputers } from "@/lib/machines";
import { type Agent, type DiskState } from "./types";

/* ------------------------------------------------------------------ */
/*  AgentRow                                                           */
/* ------------------------------------------------------------------ */

export function AgentRow({
  agent,
  diskState,
  latestByFramework,
  onViewLogs,
  onViewSkills,
  onViewMessages,
  onDelete,
  onResume,
  onStart,
  onStop,
  onRestart,
  onPause,
  busy = false,
  leftActions,
  protected: isProtected = false,
}: {
  agent: Agent;
  diskState?: DiskState | null;
  latestByFramework: Record<string, LatestVersion>;
  onViewLogs: (name: string) => void;
  onViewSkills: (name: string) => void;
  onViewMessages: (name: string) => void;
  onDelete: (name: string) => void;
  onResume: (name: string) => void;
  /** Lifecycle controls. Each button only renders when its handler is given
   *  and the agent's live state allows the action. */
  onStart?: (name: string) => void;
  onStop?: (name: string) => void;
  onRestart?: (name: string) => void;
  onPause?: (name: string) => void;
  /** A lifecycle request for this agent is in flight: disable its controls. */
  busy?: boolean;
  leftActions?: ReactNode;
  /** When true, destructive and lifecycle actions (delete, start, stop,
   *  restart, pause, resume) are hidden. */
  protected?: boolean;
}) {
  const isMobile = useIsMobile();
  const computers = useComputers();
  // The machine it runs on; a row without identity (an older answer) keeps its host.
  const hostName = agent.device_name || agent.is_controller ? machineLabel({ ...agent, name: undefined }, computers) : agent.host;
  const emoji = resolveAgentEmoji(agent.emoji, agent.framework);
  const latestForAgent = agent.framework ? latestByFramework[agent.framework] : undefined;
  const updateAvailable =
    agent.framework_version_sha &&
    latestForAgent &&
    latestForAgent.sha !== agent.framework_version_sha;
  // The framework an agent runs on (openclaw, hermes, ...). The emoji alone is
  // ambiguous, so surface the name as the identity sub-label. "none"/"generic"
  // agents have no meaningful framework, so the sub-label is simply omitted
  // (the host already has its own metadata slot, so don't repeat it here).
  const frameworkLabel =
    agent.framework && !["none", "generic"].includes(agent.framework)
      ? agent.framework
      : null;
  const subLabel = frameworkLabel;

  // Live lifecycle state. A stopped container wins over a stale paused flag
  // (Start clears the flag); otherwise a frozen container or the paused flag
  // reads as paused.
  const isStopped = agent.status === "stopped";
  const isPaused = !isStopped && Boolean(agent.paused || agent.frozen);
  const isLive = agent.status === "running" && !isPaused;

  // Only allow management actions while the agent is running.
  const running = agent.status === "running";
  const disabledCls = running
    ? "hover:bg-shell-surface-hover hover:text-shell-text"
    : "opacity-40 cursor-not-allowed";
  const disabledAria = running ? undefined : "Agent is not running";

  // Icon-button base: quiet by default, brighten on hover. >=44px tap target
  // on mobile, compact on desktop.
  const btnCls = `${isMobile ? "h-11 w-11" : "h-8 w-8"} text-shell-text-tertiary`;

  const updateDot = updateAvailable ? (
    <span
      aria-label="framework update available"
      title="framework update available"
      className="inline-block w-2 h-2 bg-amber-400 rounded-full shrink-0"
    />
  ) : null;

  // A thin vertical accent bar keyed to the agent's identity colour, hugging
  // the card's left edge (the card clips it via overflow-hidden + rounded).
  const accentBar = (
    <span
      aria-hidden="true"
      className="absolute left-0 top-0 bottom-0 w-[3px] rounded-r-[3px]"
      style={{ background: `linear-gradient(180deg, ${agent.color}, ${agent.color}aa)` }}
    />
  );

  const sizeCls = isMobile ? "h-11 w-11" : "h-8 w-8";
  const busyCls = busy ? " opacity-40 cursor-wait" : "";

  const actionButtons = (
    <>
      {!isProtected && isStopped && onStart && (
        <Button
          variant="ghost"
          size="icon"
          className={`${sizeCls} text-shell-text-tertiary hover:bg-emerald-500/15 hover:text-emerald-400${busyCls}`}
          onClick={() => onStart(agent.name)}
          disabled={busy}
          aria-label={`Start ${agent.name}`}
          title="Start agent"
        >
          <Play size={15} />
        </Button>
      )}
      {!isProtected && isPaused && (
        <Button
          variant="ghost"
          size="icon"
          className={`${sizeCls} text-amber-400 hover:bg-emerald-500/15 hover:text-emerald-400${busyCls}`}
          onClick={() => onResume(agent.name)}
          disabled={busy}
          aria-label={`Resume ${agent.name}`}
          title="Resume agent"
        >
          <Play size={15} />
        </Button>
      )}
      {!isProtected && isLive && onPause && (
        <Button
          variant="ghost"
          size="icon"
          className={`${sizeCls} text-shell-text-tertiary hover:bg-amber-500/15 hover:text-amber-400${busyCls}`}
          onClick={() => onPause(agent.name)}
          disabled={busy}
          aria-label={`Pause ${agent.name}`}
          title="Pause agent"
        >
          <Pause size={15} />
        </Button>
      )}
      {!isProtected && isLive && onRestart && (
        <Button
          variant="ghost"
          size="icon"
          className={`${sizeCls} text-shell-text-tertiary hover:bg-shell-surface-hover hover:text-shell-text${busyCls}`}
          onClick={() => onRestart(agent.name)}
          disabled={busy}
          aria-label={`Restart ${agent.name}`}
          title="Restart agent"
        >
          <RotateCw size={15} />
        </Button>
      )}
      {!isProtected && isLive && onStop && (
        <Button
          variant="ghost"
          size="icon"
          className={`${sizeCls} text-shell-text-tertiary hover:bg-red-500/15 hover:text-red-400${busyCls}`}
          onClick={() => onStop(agent.name)}
          disabled={busy}
          aria-label={`Stop ${agent.name}`}
          title="Stop agent"
        >
          <Square size={15} />
        </Button>
      )}
      <Button
        variant="ghost"
        size="icon"
        className={`${btnCls} ${disabledCls}`}
        onClick={running ? () => onViewLogs(agent.name) : undefined}
        disabled={!running}
        aria-label={`View logs for ${agent.name}${disabledAria ? ` (${disabledAria})` : ""}`}
        title={running ? "View Logs" : "Agent must be running to view logs"}
      >
        <ScrollText size={15} />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        className={`${btnCls} ${disabledCls}`}
        onClick={running ? () => onViewSkills(agent.name) : undefined}
        disabled={!running}
        aria-label={`Manage skills for ${agent.name}${disabledAria ? ` (${disabledAria})` : ""}`}
        title={running ? "Skills" : "Agent must be running to manage skills"}
      >
        <Wrench size={15} />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        className={`${btnCls} ${disabledCls}`}
        onClick={running ? () => onViewMessages(agent.name) : undefined}
        disabled={!running}
        aria-label={`View messages for ${agent.name}${disabledAria ? ` (${disabledAria})` : ""}`}
        title={running ? "Messages" : "Agent must be running to view messages"}
      >
        <MessageSquare size={15} />
      </Button>
      {!isProtected && (
        <Button
          variant="ghost"
          size="icon"
          className={`${isMobile ? "h-11 w-11" : "h-8 w-8"} text-shell-text-tertiary hover:bg-red-500/15 hover:text-red-400`}
          onClick={() => onDelete(agent.name)}
          aria-label={`Delete ${agent.name}`}
          title="Delete"
        >
          <Trash2 size={15} />
        </Button>
      )}
    </>
  );

  // Shared card surface: one radius, token colours, tactile press + focus ring.
  // The "System" agent gets a faintly elevated ring + tint.
  const cardCls = [
    "taos-card-enter group relative overflow-hidden rounded-xl bg-shell-surface shadow-[var(--shadow-card)]",
    "transition-[background-color,box-shadow,transform] duration-200",
    "hover:bg-shell-surface-hover hover:shadow-[var(--shadow-card-hover)]",
    "active:translate-y-px",
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50",
    isProtected
      ? "border border-shell-border-strong bg-[color-mix(in_srgb,var(--color-accent)_6%,transparent)]"
      : "border border-shell-border",
  ].join(" ");


  if (isMobile) {
    return (
      <Card className={`${cardCls} px-3 py-3`}>
        {accentBar}
        {/* Row 1: identity tile + name/framework + status pill */}
        <div className="flex items-center gap-2.5 min-w-0">
          <IdentityTile color={agent.color} emoji={emoji} size={36} />
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="text-shell-text font-medium text-[15px] truncate">
                {agent.display_name || agent.name}
              </span>
              {updateDot}
            </div>
            {subLabel && (
              <div className="mt-1">
                <FrameworkPill label={subLabel} />
              </div>
            )}
            <IndicatorRow agent={agent} />
          </div>
          <StatusIndicator status={agent.status} paused={isPaused} />
        </div>
        {/* Row 2: host + vectors chips */}
        <div className="flex items-center gap-2 mt-2 min-w-0">
          <MetricChip icon={Server} title={`Host: ${hostName}`} className="min-w-0 flex-1">
            <span className="font-mono tabular-nums truncate">{hostName}</span>
          </MetricChip>
          <MetricChip icon={Database} title={`${agent.vectors.toLocaleString()} vectors`}>
            <span className="tabular-nums">{agent.vectors.toLocaleString()}</span>
            <span className="text-shell-text-tertiary">vectors</span>
          </MetricChip>
        </div>
        {(isPaused || (diskState && diskState.state !== "ok")) && (
          <div className="flex flex-wrap gap-1.5 mt-2">
            {isPaused && <PausedChip />}
            {diskState && diskState.state !== "ok" && <DiskChip diskState={diskState} />}
          </div>
        )}
        {/* Row 3: action buttons */}
        <div className="flex items-center justify-between mt-1.5 -ml-1.5">
          <div className="flex items-center gap-0">{leftActions}</div>
          <div className="flex flex-wrap items-center justify-end gap-0">{actionButtons}</div>
        </div>
      </Card>
    );
  }

  return (
    <Card className={`${cardCls} flex items-center gap-4 px-4 py-3.5`}>
      {accentBar}
      {/* Identity: tile + name (with framework pill) / model */}
      <div className="flex items-center gap-3 flex-1 min-w-0">
        <IdentityTile color={agent.color} emoji={emoji} size={36} />
        <div className="min-w-0">
          <div className="flex items-center gap-2 min-w-0">
            <span className="text-shell-text font-medium text-[15px] truncate">
              {agent.display_name || agent.name}
            </span>
            {subLabel && <FrameworkPill label={subLabel} />}
            {updateDot}
          </div>
          <IndicatorRow agent={agent} />
        </div>
        {isPaused && <PausedChip />}
        {diskState && diskState.state !== "ok" && <DiskChip diskState={diskState} verbose />}
      </div>

      {/* Metadata chips: host + vectors */}
      <div className="hidden sm:flex items-center gap-2 shrink-0">
        <MetricChip icon={Server} title={`Host: ${hostName}`} className="max-w-44">
          <span className="font-mono tabular-nums truncate">{hostName}</span>
        </MetricChip>
        <MetricChip
          icon={Database}
          title={`${agent.vectors.toLocaleString()} vectors`}
        >
          <span className="tabular-nums">{agent.vectors.toLocaleString()}</span>
          <span className="text-shell-text-tertiary">vectors</span>
        </MetricChip>
      </div>

      {/* Status pill (fixed-width column so it lines up row to row) */}
      <div className="w-24 shrink-0 flex justify-end">
        <StatusIndicator status={agent.status} paused={isPaused} />
      </div>

      {/* Actions: fixed-width + right-aligned so a protected agent's 3 icons
          reserve the same column as a deployed agent's up to 7 (lifecycle
          controls plus logs, skills, messages, delete), so no column drift.
          Calm at rest, revealed on card hover / keyboard focus. */}
      <div className="flex items-center justify-end gap-1 border-l border-shell-border pl-2 shrink-0 w-[264px] opacity-100 [@media(hover:hover)]:opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity">
        {leftActions}
        {actionButtons}
      </div>
    </Card>
  );
}
