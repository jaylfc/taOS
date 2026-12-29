import { useState } from "react";
import { PillTabs } from "@/components/look";
import { AgentSkillsPanel } from "../AgentSkillsPanel";
import { AgentMessagesPanel } from "../AgentMessagesPanel";
import { AgentTracesPanel } from "./AgentTracesPanel";
import { AgentLogsPanel } from "./AgentLogsPanel";
import { AgentShortcutsPanel } from "./AgentShortcutsPanel";
import { PersonaTab } from "@/components/agent-settings/PersonaTab";
import { MemoryTab } from "@/components/agent-settings/MemoryTab";
import { FrameworkTab } from "@/components/agent-settings/FrameworkTab";
import { PermissionsTab } from "@/components/agent-settings/PermissionsTab";
import { MigrationBanner } from "@/components/MigrationBanner";
import { type Agent } from "./types";
import { agentState, neverSetUp } from "./agent-state";
import { AgentTrouble } from "./AgentTrouble";
import { type AgentShortcut } from "@/hooks/use-agent-shortcuts";
import { COLUMN, QUIET_TEXT } from "./look";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "logs", label: "Logs" },
  { id: "traces", label: "Traces" },
  { id: "persona", label: "Persona" },
  { id: "memory", label: "Memory" },
  { id: "framework", label: "Framework" },
  { id: "permissions", label: "Permissions" },
  { id: "skills", label: "Skills" },
  { id: "messages", label: "Messages" },
  { id: "shortcuts", label: "Shortcuts" },
] as const;

export type DetailTab = (typeof TABS)[number]["id"];

/** One agent's page: header, then its parts as tabs. */
export function AgentDetailPanel({
  agent,
  tab,
  onTab,
  header,
  overview,
  onAgentUpdated,
  onShortcutLaunch,
}: {
  agent: Agent;
  tab: DetailTab;
  onTab: (tab: DetailTab) => void;
  header: React.ReactNode;
  overview: React.ReactNode;
  onAgentUpdated: () => void;
  onShortcutLaunch: (agentId: string, shortcut: AgentShortcut) => void;
}) {
  const name = agent.name;
  const running = agent.status === "running";
  // Once open, the parts stay: a stop must not throw away what is half typed.
  const [wasRunning, setWasRunning] = useState(running);
  if (running && !wasRunning) setWasRunning(true);
  const all = running || wasRunning;
  const state = agentState(agent);
  // An agent in error keeps its logs: they are where the reason shows.
  const open = state === "error" && !neverSetUp(agent) ? TABS.slice(0, 2) : [TABS[0]];
  const current: DetailTab = all || open.some((t) => t.id === tab) ? tab : "overview";

  const dismissMigrationBanner = async () => {
    try {
      const res = await fetch(`/api/agents/${encodeURIComponent(name)}/dismiss-migration-banner`, { method: "POST" });
      if (res.ok) onAgentUpdated();
    } catch {
      // Network error: the banner stays, the person can try again.
    }
  };

  const addPersonaClick = async () => {
    await dismissMigrationBanner();
    onTab("persona");
  };

  return (
    <div className="flex h-full min-h-0 flex-col overflow-auto px-6 py-5 max-md:px-4">
      <div className={`${COLUMN} flex min-h-full flex-col gap-4`}>
        {header}
        <AgentTrouble agent={agent} />
        <MigrationBanner agent={agent} onDismiss={dismissMigrationBanner} onAddPersona={addPersonaClick} />
        <PillTabs
          id="agent"
          label="Agent detail tabs"
          className="md:rounded-[20px] md:[&_[role=tablist]]:flex-wrap"
          tabs={all ? TABS.map((t) => ({ ...t, panelId: "agent-panel" })) : open.map((t) => ({ ...t, panelId: "agent-panel" }))}
          active={current}
          onSelect={(id) => onTab(id as DetailTab)}
        />
        {!all && (
          <p className={`m-0 text-sm ${QUIET_TEXT}`}>
            {state === "stopped" && "Logs cannot be read while the agent is stopped. Start it to see them. "}
            {neverSetUp(agent) && "There are no logs: the agent was never set up. "}
            {state === "deploying" && "Logs appear once the agent has been set up. "}
            Skills, messages and settings are available while the agent runs.
          </p>
        )}
        <div
          id="agent-panel"
          role="tabpanel"
          aria-labelledby={`agent-tab-${current}`}
          className={current === "overview" ? "shrink-0" : "min-h-[24rem] flex-1 basis-0 overflow-hidden rounded-[20px] bg-shell-bg-deep"}
        >
          {current === "overview" && overview}
          {current === "logs" && <AgentLogsPanel agentName={name} state={state} />}
          {current === "traces" && <AgentTracesPanel agentName={name} />}
          {current === "persona" && <PersonaTab agent={agent} onUpdated={onAgentUpdated} />}
          {current === "memory" && <MemoryTab agent={agent} onUpdated={onAgentUpdated} />}
          {current === "framework" && <FrameworkTab agent={agent} onUpdated={onAgentUpdated} />}
          {current === "permissions" && <PermissionsTab key={name} agent={agent} onUpdated={onAgentUpdated} />}
          {current === "skills" && <AgentSkillsPanel agentId={name} framework={agent.framework || "smolagents"} />}
          {current === "messages" && <AgentMessagesPanel agentName={name} />}
          {current === "shortcuts" && <AgentShortcutsPanel agentName={name} onLaunch={onShortcutLaunch} />}
        </div>
      </div>
    </div>
  );
}
