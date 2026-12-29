import { useState } from "react";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { Bot, Plus, HardDrive, MessageSquare, Upload } from "lucide-react";
import { Button } from "@/components/ui";
import { type Agent } from "./agents/types";
import { AgentRow } from "./agents/AgentRow";
import { AgentDetailPanel, type DetailTab } from "./agents/AgentDetailPanel";
import { TaosAgentDetailPanel } from "./agents/TaosAgentDetailPanel";
import { DeployWizard } from "./agents/DeployWizard";
import { ImportWizard } from "./agents/ImportWizard";
import { ArchivedAgentsPanel } from "./agents/ArchivedAgents";
import { RegistryPanel } from "./agents/RegistryPanel";
import { BaseImagesPanel } from "./agents/BaseImagesPanel";
import { RequestsPanel } from "./agents/RequestsPanel";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useAgentsData } from "./agents/use-agents-data";
import { useAgentActions, LIFECYCLE_LABEL } from "./agents/use-agent-actions";

/* ------------------------------------------------------------------ */
/*  AgentsApp (main)                                                   */
/* ------------------------------------------------------------------ */

// Minimal fixed representation of the taOS system agent as an Agent shape.
// Status is always "running" — it is host-resident and cannot be stopped.
const TAOS_AGENT_STUB: Agent = {
  name: "taos-agent",
  display_name: "taOS Agent",
  host: "localhost",
  is_controller: true,
  color: "#06b6d4",
  emoji: "🤖",
  status: "running",
  vectors: 0,
  framework: "opencode",
  paused: false,
};

/** Placeholder card shown while the agent list is loading. Matches the
 *  AgentRow shape (identity tile + two-line stack + trailing metric) with a
 *  shimmer that respects prefers-reduced-motion (see tokens.css). */
function AgentRowSkeleton() {
  return (
    <div
      className="flex items-center gap-3 px-4 py-3.5 rounded-xl border border-shell-border bg-shell-surface shadow-[var(--shadow-card)]"
      aria-hidden="true"
    >
      <div className="taos-shimmer h-9 w-9 rounded-lg bg-shell-surface-active shrink-0" />
      <div className="flex-1 min-w-0 space-y-2">
        <div className="taos-shimmer h-3.5 w-40 max-w-[60%] rounded bg-shell-surface-active" />
        <div className="taos-shimmer h-2.5 w-24 max-w-[40%] rounded bg-shell-surface-active" />
      </div>
      <div className="taos-shimmer h-3 w-16 rounded bg-shell-surface-active shrink-0" />
    </div>
  );
}

export function AgentsApp({ windowId: _windowId }: { windowId: string }) {
  const [wizardOpen, setWizardOpen] = useState(false);
  const [importWizardOpen, setImportWizardOpen] = useState(false);
  const [detail, setDetail] = useState<{ name: string; tab: DetailTab } | null>(null);
  const [taosDetailOpen, setTaosDetailOpen] = useState(false);
  const isMobile = useIsMobile();
  const data = useAgentsData();
  const {
    agents, archived, loading, diskStates, latestByFramework, taosModel,
    contentTab, setContentTab, pendingRequestCount, isAdmin, ownsAgent, fetchAgents, fetchArchived,
  } = data;
  const {
    quotaErrors, busyAgents, pendingConfirm, setPendingConfirm, runLifecycle, handleResume,
    handleDelete, handleRestore, handlePurge, handleExpandQuota, handleAuditWithAgent, handleShortcutLaunch,
  } = useAgentActions(data, (name) => { if (detail?.name === name) setDetail(null); });

  function handleWizardClose(deployed?: boolean) {
    setWizardOpen(false);
    if (deployed) {
      fetchAgents();
      fetchArchived();
    }
  }

  function handleImportWizardClose(imported?: boolean) {
    setImportWizardOpen(false);
    if (imported) {
      fetchAgents();
      fetchArchived();
    }
  }


  // Full-window detail view for a regular agent
  if (detail) {
    const agent = agents.find((a) => a.name === detail.name);
    if (agent) {
      return (
        <div className="flex flex-col h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
          {/* Back header */}
          <div className="flex items-center gap-2 px-3 py-2 border-b border-white/5 shrink-0 select-none">
            <button
              type="button"
              aria-label="Back to agents"
              onClick={() => setDetail(null)}
              className="flex items-center gap-1 rounded-lg px-2 py-1 text-sm text-shell-text-secondary hover:text-shell-text hover:bg-white/5 transition-colors"
            >
              ← Back
            </button>
            <span className="text-sm font-medium text-shell-text truncate">
              {agent.display_name || agent.name}
            </span>
          </div>
          <div className="flex flex-1 min-h-0 flex-col overflow-hidden select-text">
            <AgentDetailPanel
              agent={agent}
              initialTab={detail.tab}
              onClose={() => setDetail(null)}
              onAgentUpdated={fetchAgents}
              onShortcutLaunch={handleShortcutLaunch}
              fullHeight
            />
          </div>
          <DeployWizard open={wizardOpen} onClose={handleWizardClose} />
          <ImportWizard open={importWizardOpen} onClose={handleImportWizardClose} />
        </div>
      );
    }
    // Agent not found — fall through to list (clears stale detail)
    setDetail(null);
  }

  // Full-window detail view for the taOS system agent
  if (taosDetailOpen) {
    return (
      <div className="flex flex-col h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
        {/* Back header */}
        <div className="flex items-center gap-2 px-3 py-2 border-b border-white/5 shrink-0 select-none">
          <button
            type="button"
            aria-label="Back to agents"
            onClick={() => setTaosDetailOpen(false)}
            className="flex items-center gap-1 rounded-lg px-2 py-1 text-sm text-shell-text-secondary hover:text-shell-text hover:bg-white/5 transition-colors"
          >
            ← Back
          </button>
          <span className="text-sm font-medium text-shell-text truncate">taOS Agent</span>
        </div>
        <div className="flex flex-1 min-h-0 flex-col overflow-hidden select-text">
          <TaosAgentDetailPanel onClose={() => setTaosDetailOpen(false)} fullHeight />
        </div>
        <DeployWizard open={wizardOpen} onClose={handleWizardClose} />
        <ImportWizard open={importWizardOpen} onClose={handleImportWizardClose} />
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text relative">
      {/* Toolbar */}
      <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-white/5 select-none">
        <div className="flex items-center gap-2 min-w-0">
          <Bot size={18} className="text-accent shrink-0" />
          <h1 className="text-sm font-semibold shrink-0">Agents</h1>
          <span className="text-xs text-shell-text-tertiary truncate">
            {agents.length} deployed
          </span>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {/* On mobile the labels are dropped to icon-only so the two actions
              plus the title fit without truncating "N deployed". */}
          <Button
            onClick={() => setImportWizardOpen(true)}
            size={isMobile ? "icon" : "sm"}
            variant="outline"
            className={isMobile ? "h-11 w-11" : undefined}
            aria-label="Import an existing agent"
          >
            <Upload size={isMobile ? 18 : 14} />
            {!isMobile && "Import Agent"}
          </Button>
          <Button
            onClick={() => setWizardOpen(true)}
            size={isMobile ? "icon" : "sm"}
            className={`text-white shadow-lg hover:shadow-xl hover:-translate-y-0.5 hover:brightness-110 border-0${isMobile ? " h-11 w-11" : ""}`}
            style={{ background: "linear-gradient(135deg, #8b92a3, #5b6170)" }}
            aria-label="Deploy new agent"
          >
            <Plus size={isMobile ? 18 : 14} />
            {!isMobile && "Deploy Agent"}
          </Button>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto">
        {loading ? (
          <div className="p-4 space-y-2" aria-busy="true" aria-label="Loading agents">
            {[0, 1, 2].map((i) => (
              <AgentRowSkeleton key={i} />
            ))}
          </div>
        ) : agents.length === 0 && archived.length === 0 ? (
          <div className="flex flex-col h-full min-h-0">
            <div className="p-4">
              <AgentRow
                agent={{ ...TAOS_AGENT_STUB, model: taosModel }}
                diskState={null}
                latestByFramework={latestByFramework}
                onViewLogs={() => setTaosDetailOpen(true)}
                onViewSkills={() => setTaosDetailOpen(true)}
                onViewMessages={() => setTaosDetailOpen(true)}
                onDelete={() => {}}
                onResume={() => {}}
                protected
              />
            </div>
            <div className="flex flex-col items-center justify-center flex-1 gap-4 px-4 pb-8">
              <div className="w-16 h-16 rounded-lg flex items-center justify-center bg-shell-surface border border-shell-border">
                <Bot size={30} className="text-shell-text-tertiary" />
              </div>
              <div className="text-center">
                <p className="text-base font-medium text-shell-text mb-1">No agents of your own yet</p>
                <p className="text-sm text-shell-text-secondary max-w-xs">Deploy your first AI agent to start automating tasks on your device.</p>
              </div>
              <Button
                onClick={() => setWizardOpen(true)}
                className="text-white shadow-lg hover:shadow-xl hover:-translate-y-0.5 hover:brightness-110 border-0 mt-1"
                style={{ background: "linear-gradient(135deg, #8b92a3, #5b6170)" }}
                aria-label="Deploy agent"
              >
                <Plus size={15} />
                Deploy Agent
              </Button>
            </div>
          </div>
        ) : agents.length === 0 ? (
          <div className="p-4">
            <AgentRow
              agent={{ ...TAOS_AGENT_STUB, model: taosModel }}
              diskState={null}
              latestByFramework={latestByFramework}
              onViewLogs={() => setTaosDetailOpen(true)}
              onViewSkills={() => setTaosDetailOpen(true)}
              onViewMessages={() => setTaosDetailOpen(true)}
              onDelete={() => {}}
              onResume={() => {}}
              protected
            />
            <ArchivedAgentsPanel
              archived={archived}
              onRestore={handleRestore}
              onPurge={handlePurge}
            />
            <nav
              className="flex items-center gap-1 border-b border-white/5"
              aria-label="Content tabs"
              role="tablist"
            >
              <button
                type="button"
                id="registry-tab-0"
                role="tab"
                aria-selected={contentTab === "registry"}
                aria-controls="registry-panel-0"
                onClick={() => setContentTab("registry")}
                className={`text-xs font-medium px-3 py-2 transition-colors ${
                  contentTab === "registry"
                    ? "text-shell-text border-b-2 border-accent"
                    : "text-shell-text-secondary hover:text-shell-text"
                }`}
              >
                Registry
              </button>
              {(isAdmin || ownsAgent) && (
                <button
                  type="button"
                  id="requests-tab-0"
                  role="tab"
                  aria-selected={contentTab === "requests"}
                  aria-controls="requests-panel-0"
                  onClick={() => setContentTab("requests")}
                  className={`text-xs font-medium px-3 py-2 transition-colors relative ${
                    contentTab === "requests"
                      ? "text-shell-text border-b-2 border-accent"
                      : "text-shell-text-secondary hover:text-shell-text"
                  }`}
                >
                  Requests
                  {pendingRequestCount > 0 && (
                    <span className="ml-1.5 inline-flex items-center justify-center rounded-full bg-amber-500/20 text-amber-300 text-[10px] px-1.5 py-0.5 min-w-[18px]">
                      {pendingRequestCount}
                    </span>
                  )}
                </button>
              )}
            </nav>
            {contentTab === "registry" ? (
              <div id="registry-panel-0" role="tabpanel" aria-labelledby="registry-tab-0">
                <RegistryPanel />
                <BaseImagesPanel />
              </div>
            ) : (
              <div
                id="requests-panel-0"
                role="tabpanel"
                aria-labelledby="requests-tab-0"
                className="mt-3 rounded-lg border border-white/5 bg-white/[0.02] min-h-[200px]"
              >
                <RequestsPanel />
              </div>
            )}
          </div>
        ) : (
          <div className="p-4">
            <div className="mb-3">
              <AgentRow
                agent={{ ...TAOS_AGENT_STUB, model: taosModel }}
                diskState={null}
                latestByFramework={latestByFramework}
                onViewLogs={() => setTaosDetailOpen(true)}
                onViewSkills={() => setTaosDetailOpen(true)}
                onViewMessages={() => setTaosDetailOpen(true)}
                onDelete={() => {}}
                onResume={() => {}}
                protected
              />
            </div>

            {/* Disk quota notification cards */}
            {agents
              .filter((a) => diskStates[a.name] != null && diskStates[a.name]!.state !== "ok")
              .map((agent) => {
                const ds = diskStates[agent.name]!;
                const isHard = ds.state === "hard";
                return (
                  <div
                    key={`quota-card-${agent.name}`}
                    className={`mb-3 px-4 py-3 rounded-lg border ${
                      isHard
                        ? "bg-red-500/10 border-red-500/30"
                        : "bg-amber-500/10 border-amber-500/30"
                    }`}
                    role="alert"
                    aria-label={`Disk quota warning for ${agent.display_name || agent.name}`}
                  >
                    <div className={`text-xs font-medium mb-2 ${isHard ? "text-red-400" : "text-amber-400"}`}>
                      Disk quota {isHard ? "full" : "warning"} — {agent.display_name || agent.name} at {ds.percent}%
                    </div>
                    {quotaErrors[agent.name] && (
                      <div className="text-xs text-red-400 mb-2" role="alert">
                        {quotaErrors[agent.name]}
                      </div>
                    )}
                    <div className="flex items-center gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleExpandQuota(agent.name, ds.quota_gib)}
                        aria-label={`Expand disk quota for ${agent.name} by 10 GB`}
                        className={isHard ? "border-red-500/30 hover:bg-red-500/10" : "border-amber-500/30 hover:bg-amber-500/10"}
                      >
                        <HardDrive size={13} aria-hidden="true" />
                        Expand +10 GB
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => handleAuditWithAgent(agent.name)}
                        aria-label={`Audit disk usage with ${agent.name}`}
                      >
                        <MessageSquare size={13} aria-hidden="true" />
                        Audit with agent
                      </Button>
                    </div>
                  </div>
                );
              })}
            <div className="space-y-3" role="list" aria-label="Agent list">
              {agents.map((agent) => (
                <AgentRow
                  key={agent.name}
                  agent={agent}
                  diskState={diskStates[agent.name] ?? null}
                  latestByFramework={latestByFramework}
                  onViewLogs={(name) => setDetail({ name, tab: "logs" })}
                  onViewSkills={(name) => setDetail({ name, tab: "skills" })}
                  onViewMessages={(name) => setDetail({ name, tab: "messages" })}
                  onDelete={handleDelete}
                  onResume={handleResume}
                  onStart={(name) => void runLifecycle(name, "start")}
                  onPause={(name) => void runLifecycle(name, "pause")}
                  onStop={(name) => setPendingConfirm({ name, action: "stop" })}
                  onRestart={(name) => setPendingConfirm({ name, action: "restart" })}
                  busy={Boolean(busyAgents[agent.name])}
                />
              ))}
            </div>
            <ArchivedAgentsPanel
              archived={archived}
              onRestore={handleRestore}
              onPurge={handlePurge}
            />
            <nav
              className="flex items-center gap-1 border-b border-white/5"
              aria-label="Content tabs"
              role="tablist"
            >
              <button
                type="button"
                id="registry-tab-1"
                role="tab"
                aria-selected={contentTab === "registry"}
                aria-controls="registry-panel-1"
                onClick={() => setContentTab("registry")}
                className={`text-xs font-medium px-3 py-2 transition-colors ${
                  contentTab === "registry"
                    ? "text-shell-text border-b-2 border-accent"
                    : "text-shell-text-secondary hover:text-shell-text"
                }`}
              >
                Registry
              </button>
              {(isAdmin || ownsAgent) && (
                <button
                  type="button"
                  id="requests-tab-1"
                  role="tab"
                  aria-selected={contentTab === "requests"}
                  aria-controls="requests-panel-1"
                  onClick={() => setContentTab("requests")}
                  className={`text-xs font-medium px-3 py-2 transition-colors relative ${
                    contentTab === "requests"
                      ? "text-shell-text border-b-2 border-accent"
                      : "text-shell-text-secondary hover:text-shell-text"
                  }`}
                >
                  Requests
                  {pendingRequestCount > 0 && (
                    <span className="ml-1.5 inline-flex items-center justify-center rounded-full bg-amber-500/20 text-amber-300 text-[10px] px-1.5 py-0.5 min-w-[18px]">
                      {pendingRequestCount}
                    </span>
                  )}
                </button>
              )}
            </nav>
            {contentTab === "registry" ? (
              <div id="registry-panel-1" role="tabpanel" aria-labelledby="registry-tab-1">
                <RegistryPanel />
                <BaseImagesPanel />
              </div>
            ) : (
              <div
                id="requests-panel-1"
                role="tabpanel"
                aria-labelledby="requests-tab-1"
                className="mt-3 rounded-lg border border-white/5 bg-white/[0.02] min-h-[200px]"
              >
                <RequestsPanel />
              </div>
            )}
          </div>
        )}
      </div>

      <ConfirmDialog
        open={pendingConfirm !== null}
        title={
          pendingConfirm
            ? `${LIFECYCLE_LABEL[pendingConfirm.action]} ${pendingConfirm.name}?`
            : ""
        }
        message={
          pendingConfirm?.action === "stop"
            ? "The agent's container shuts down and the agent stops answering until you start it again."
            : "The agent's container restarts. Work in progress may be interrupted."
        }
        confirmLabel={pendingConfirm ? LIFECYCLE_LABEL[pendingConfirm.action] : "Confirm"}
        danger={pendingConfirm?.action === "stop"}
        onConfirm={() => {
          const pending = pendingConfirm;
          setPendingConfirm(null);
          if (pending) void runLifecycle(pending.name, pending.action);
        }}
        onCancel={() => setPendingConfirm(null)}
      />

      {/* Deploy wizard overlay */}
      <DeployWizard open={wizardOpen} onClose={handleWizardClose} />
      <ImportWizard open={importWizardOpen} onClose={handleImportWizardClose} />
    </div>
  );
}

// TODO (#144): Cluster widget KV quant chip.
// Once a backend actually reports a type beyond fp16, add a small chip to the
// loaded-model row in ActivityApp's cluster widget showing the active KV
// quant mode.  The chip should be absent when the mode is fp16 (the default),
// visible for anything else.  The data is already in ClusterWorker
// kv_cache_quant_support and flows through to the model list in
// /api/cluster/backends.  No dead widget today — wait for a real reporter.
