import { type ReactNode } from "react";
import { PauseCircle, HardDrive, type Server } from "lucide-react";
import { type Agent, type DiskState } from "./types";

type AgentStatus = Agent["status"];

/** Semantic colour + copy for the status indicator. Colour here carries
 *  meaning (running/paused/error), so Tailwind colour utilities are allowed,
 *  kept at tasteful alpha so they read in both the dark and light themes. The
 *  pill tints its background + border from the same semantic colour. */
type StatusMeta = { label: string; dot: string; text: string; pill: string; pulse: boolean };

const STATUS_STOPPED: StatusMeta = {
  label: "Stopped",
  dot: "bg-shell-text-tertiary",
  text: "text-shell-text-tertiary",
  pill: "bg-shell-surface-hover border-shell-border",
  pulse: false,
};
const STATUS_META: Record<string, StatusMeta> = {
  running: { label: "Running", dot: "bg-emerald-400", text: "text-emerald-400", pill: "bg-emerald-500/12 border-emerald-500/25", pulse: true },
  stopped: STATUS_STOPPED,
  error: { label: "Error", dot: "bg-red-400", text: "text-red-400", pill: "bg-red-500/12 border-red-500/25", pulse: false },
  deploying: { label: "Deploying", dot: "bg-amber-400", text: "text-amber-400", pill: "bg-amber-500/12 border-amber-500/25", pulse: false },
};

const STATUS_PAUSED: StatusMeta = {
  label: "Paused",
  dot: "bg-amber-400",
  text: "text-amber-400",
  pill: "bg-amber-500/12 border-amber-500/25",
  pulse: false,
};

/** A pill chip with a glowing dot + label conveying live agent state. The
 *  running dot breathes via a halo that is disabled under
 *  prefers-reduced-motion (see tokens.css). */
export function StatusIndicator({ status, paused }: { status: AgentStatus; paused?: boolean }) {
  // A paused agent reads as paused regardless of its container status.
  const meta: StatusMeta = paused ? STATUS_PAUSED : STATUS_META[status] ?? STATUS_STOPPED;
  return (
    <span
      className={`inline-flex items-center gap-1.5 shrink-0 rounded-full border px-2.5 py-1 ${meta.pill}`}
      aria-label={`Status: ${meta.label}`}
    >
      <span className="relative inline-flex h-1.5 w-1.5 shrink-0">
        {meta.pulse && (
          <span
            aria-hidden="true"
            className={`taos-status-pulse absolute inset-0 rounded-full ${meta.dot}`}
          />
        )}
        <span className={`relative inline-flex h-1.5 w-1.5 rounded-full ${meta.dot}`} />
      </span>
      <span className={`text-xs font-semibold ${meta.text}`}>{meta.label}</span>
    </span>
  );
}

/** The agent-identity tile: a glossy, colour-tinted rounded square holding the
 *  emoji. The gradient + tinted border + inner highlight + soft glow give it the
 *  Store's depth (the colour is the agent's own identity colour, not a theme
 *  literal, so it carries per-agent meaning and reads in both themes). */
export function IdentityTile({ color, emoji, size = 36 }: { color: string; emoji: string; size?: number }) {
  return (
    <span
      className="relative inline-flex items-center justify-center rounded-xl border shrink-0 overflow-hidden"
      style={{
        width: size,
        height: size,
        background: `linear-gradient(145deg, ${color}38, ${color}12)`,
        borderColor: `${color}40`,
        boxShadow: `inset 0 1px 0 0 ${color}33, 0 3px 10px -3px ${color}2b`,
      }}
      aria-hidden="true"
    >
      <span className="relative text-lg leading-none">{emoji}</span>
    </span>
  );
}

/** The framework an agent runs on (openclaw, hermes, ...) as a small uppercase
 *  accent-tinted pill, echoing the Store's framework tags. */
export function FrameworkPill({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center rounded-full bg-accent/12 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-accent border border-accent/20 shrink-0">
      {label}
    </span>
  );
}

/** A compact metadata chip (host, vectors) with a small leading icon, matching
 *  the mockup's `.chip`: deep surface, hairline border, rounded-full. */
export function MetricChip({
  icon: Icon,
  children,
  title,
  className = "",
}: {
  icon: typeof Server;
  children: ReactNode;
  title?: string;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full bg-shell-bg-deep border border-shell-border px-2.5 py-1 text-[11px] text-shell-text-secondary ${className}`}
      title={title}
    >
      <Icon size={11} className="text-shell-text-tertiary shrink-0" aria-hidden="true" />
      {children}
    </span>
  );
}

export function PausedChip() {
  return (
    <span
      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-amber-500/15 text-amber-400 border border-amber-500/25"
      title="This agent is paused"
    >
      <PauseCircle size={10} aria-hidden="true" />
      paused
    </span>
  );
}

/** The model label under an agent's identity: plain muted text, no pill or
 *  icon. Renders nothing when there is no model. */
export function IndicatorRow({ agent }: { agent: Agent }) {
  if (!agent.model) return null;
  return (
    <span
      className="block mt-0.5 text-[11px] text-shell-text-tertiary font-mono truncate"
      title={`Model: ${agent.model}`}
    >
      {agent.model}
    </span>
  );
}

export function DiskChip({ diskState, verbose }: { diskState: DiskState; verbose?: boolean }) {
  const isHard = diskState.state === "hard";
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium border ${
        isHard
          ? "bg-red-500/15 text-red-400 border-red-500/25"
          : "bg-amber-500/15 text-amber-400 border-amber-500/25"
      }`}
      title={
        isHard
          ? "Full - agent paused until user action"
          : `Used more than ${diskState.percent}% - needs audit or expand`
      }
      aria-label={`Disk usage: ${diskState.used_gib}/${diskState.quota_gib} GiB (${diskState.percent}%)`}
    >
      <HardDrive size={10} aria-hidden="true" />
      {diskState.used_gib}/{diskState.quota_gib} GiB{verbose ? ` (${diskState.percent}%)` : ""}
    </span>
  );
}
