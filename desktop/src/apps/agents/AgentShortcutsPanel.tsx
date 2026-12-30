import { ExternalLink, Play, Stethoscope, Terminal, Wrench } from "lucide-react";
import { PillButton } from "@/components/look";
import { useAgentShortcuts, type AgentShortcut, type ShortcutIcon } from "@/hooks/use-agent-shortcuts";
import { QUIET_TEXT } from "./look";

const SHORTCUT_ICON: Record<ShortcutIcon, typeof Play> = {
  terminal: Terminal,
  tui: Wrench,
  dashboard: ExternalLink,
  diagnostic: Stethoscope,
};

export function AgentShortcutsPanel({
  agentName,
  onLaunch,
}: {
  agentName: string;
  onLaunch: (agentId: string, shortcut: AgentShortcut) => void;
}) {
  const { shortcuts, loading, error, refetch } = useAgentShortcuts(agentName);
  return (
    <div className="flex h-full flex-col gap-4 overflow-auto p-4">
      <p className={`m-0 text-[13px] ${QUIET_TEXT}`}>
        Developer access. These shortcuts open developer tools for this agent, for advanced use and debugging.
      </p>
      {loading ? (
        <p className={`m-0 text-sm ${QUIET_TEXT}`}>Loading shortcuts…</p>
      ) : error ? (
        <div className="flex flex-col items-start gap-2">
          <p role="alert" className="m-0 text-sm">Failed to load shortcuts: {error}</p>
          <PillButton onClick={refetch}>Retry</PillButton>
        </div>
      ) : shortcuts.length === 0 ? (
        <p className={`m-0 text-sm ${QUIET_TEXT}`}>No shortcuts configured for this agent.</p>
      ) : (
        <div className="flex flex-col items-start gap-2" role="list" aria-label="Agent shortcuts">
          {shortcuts.map((shortcut) => (
            <div key={shortcut.idx} role="listitem">
              <PillButton icon={SHORTCUT_ICON[shortcut.icon] ?? Play} onClick={() => onLaunch(agentName, shortcut)}>
                {shortcut.label}
              </PillButton>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
