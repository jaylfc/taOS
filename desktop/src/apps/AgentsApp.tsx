import { useEffect, useRef, useState } from "react";
import { subscribeOpenAgent, takeOpenAgent, type AgentHandoff } from "@/lib/agent-handoff";
import { ChevronLeft, Upload } from "lucide-react";
import { PillButton, RoundButton, useCompact } from "@/components/look";
import { AgentDetailPanel, type DetailTab } from "./agents/AgentDetailPanel";
import { AgentHeader, updateAvailable } from "./agents/AgentHeader";
import { AgentOverview } from "./agents/AgentOverview";
import { AgentRows, NoAgents } from "./agents/AgentRows";
import { AgentSide, type Section } from "./agents/AgentSide";
import { Ask } from "./agents/Ask";
import { DiskWarnings } from "./agents/DiskWarnings";
import { SectionPage } from "./agents/SectionPage";
import { TaosAgentDetailPanel } from "./agents/TaosAgentDetailPanel";
import { DeployWizard } from "./agents/DeployWizard";
import { ImportWizard } from "./agents/ImportWizard";
import { agentMenu, type AgentActions } from "./agents/agent-menu";
import { useAgentsData } from "./agents/use-agents-data";
import { useAgentActions } from "./agents/use-agent-actions";
import { messageGuest } from "./agents/message-guest";
import { QUIET_TEXT } from "./agents/look";

type View =
  | { kind: "home" }
  | { kind: "taos" }
  | { kind: "agent"; name: string; tab: DetailTab }
  | { kind: "section"; id: Section };

export function AgentsApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [view, setView] = useState<View>({ kind: "home" });
  const [query, setQuery] = useState("");
  const [wizardOpen, setWizardOpen] = useState(false);
  const [importWizardOpen, setImportWizardOpen] = useState(false);
  const data = useAgentsData();
  const { agents, archived, loading, failed, diskStates, latestByFramework, isAdmin, ownsAgent, fetchAgents } = data;
  const act = useAgentActions(data, (name) =>
    setView((v) => (v.kind === "agent" && v.name === name ? { kind: "home" } : v)),
  );

  const home = () => setView({ kind: "home" });
  const selected = view.kind === "agent" ? agents.find((a) => a.name === view.name) : undefined;
  // asked for from another app: this list can be older than the agent, so it is read again before it says "gone"
  const [awaited, setAwaited] = useState<string | null>(null);
  const gone = view.kind === "agent" && !selected && !loading && !failed && awaited !== view.name;
  useEffect(() => {
    if (gone) setView({ kind: "home" });
  }, [gone]);
  const showRequests = isAdmin || ownsAgent;
  const section = view.kind === "section" && (view.id !== "requests" || showRequests) ? view.id : null;

  const actions: AgentActions = {
    open: (name, tab = "overview") => setView({ kind: "agent", name, tab }),
    run: (name, action) => void act.runLifecycle(name, action),
    ask: act.askLifecycle,
    remove: act.askDelete,
  };

  useEffect(() => {
    const show = ({ slug, tab = "overview" }: AgentHandoff) => {
      setAwaited(slug);
      setView({ kind: "agent", name: slug, tab });
      void fetchAgents().finally(() => setAwaited((a) => (a === slug ? null : a)));
    };
    const pending = takeOpenAgent();
    if (pending) show(pending);
    return subscribeOpenAgent(show);
  }, [fetchAgents]);

  const closeWizard = (done: boolean | undefined, close: (open: boolean) => void) => {
    close(false);
    if (done) {
      void data.fetchAgents();
      void data.fetchArchived();
    }
  };

  const none = !loading && !failed && agents.length === 0 && data.guests.length === 0;
  const paneOpen = Boolean(selected) || view.kind === "taos" || section !== null;

  const side = (
    <AgentSide
      query={query}
      onQuery={setQuery}
      onDeploy={() => setWizardOpen(true)}
      onImport={() => setImportWizardOpen(true)}
      section={section}
      onSection={(id) => setView({ kind: "section", id })}
      showRequests={showRequests}
      requestCount={data.pendingRequestCount}
      archivedCount={archived.length}
    >
      <DiskWarnings
        agents={agents}
        diskStates={diskStates}
        errors={act.quotaErrors}
        onExpand={act.handleExpandQuota}
        onAudit={act.handleAuditWithAgent}
      />
      <AgentRows
        data={data}
        query={query}
        selected={selected?.name ?? null}
        taosSelected={view.kind === "taos"}
        onTaos={() => setView({ kind: "taos" })}
        actions={actions}
        busy={act.busyAgents}
        onMessageGuest={isAdmin ? (name) => void messageGuest(name) : undefined}
      />
      {compact && none && <NoAgents onDeploy={() => setWizardOpen(true)} />}
    </AgentSide>
  );

  let pane = null;
  if (selected && view.kind === "agent") {
    const busy = Boolean(act.busyAgents[selected.name]);
    const disk = diskStates[selected.name];
    pane = (
      <AgentDetailPanel
        key={selected.name}
        agent={selected}
        tab={view.tab}
        onTab={(tab) => setView({ kind: "agent", name: selected.name, tab })}
        header={
          <AgentHeader
            agent={selected}
            diskState={disk}
            latestByFramework={latestByFramework}
            menu={agentMenu(selected, actions, busy).slice(1)}
            onViewMessages={(name) => actions.open(name, "messages")}
            onStart={(name) => actions.run(name, "start")}
            onPause={(name) => actions.run(name, "pause")}
            onResume={(name) => actions.run(name, "resume")}
            onStop={(name) => actions.ask(name, "stop")}
            onRestart={(name) => actions.ask(name, "restart")}
            busy={busy}
          />
        }
        overview={<AgentOverview agent={selected} diskState={disk} update={updateAvailable(selected, latestByFramework)} />}
        onAgentUpdated={data.fetchAgents}
        onShortcutLaunch={act.handleShortcutLaunch}
      />
    );
  } else if (view.kind === "taos") {
    pane = <TaosAgentDetailPanel onClose={home} fullHeight />;
  } else if (section) {
    pane = <SectionPage section={section} archived={archived} onRestore={act.askRestore} onPurge={act.askPurge} />;
  }

  return (
    <div ref={root} className="relative flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text max-md:[&_button:not([role=switch])]:min-h-11 max-md:[&_select]:min-h-11">
      {(!compact || !paneOpen) && side}
      {compact ? (
        paneOpen && (
          <div className="flex min-h-0 min-w-0 flex-1 flex-col select-text">
            <div className="flex shrink-0 items-center px-3 pt-3">
              <RoundButton icon={ChevronLeft} label="Back to agents" onClick={home} />
            </div>
            <div className="min-h-0 flex-1">{pane}</div>
          </div>
        )
      ) : (
        <main className="min-h-0 min-w-0 flex-1 select-text">
          {pane ?? (
            <div className="flex h-full flex-col items-center justify-center overflow-auto p-6 text-center">
              {none ? (
                <NoAgents onDeploy={() => setWizardOpen(true)} />
              ) : (
                <p className={`m-0 text-sm ${QUIET_TEXT}`}>Choose an agent to see what it is doing.</p>
              )}
              {none && (
                <PillButton icon={Upload} accessibleName="Import an existing agent file" onClick={() => setImportWizardOpen(true)}>
                  Import Agent
                </PillButton>
              )}
            </div>
          )}
        </main>
      )}
      {act.question && <Ask question={act.question} onClose={() => act.setQuestion(null)} />}
      <DeployWizard open={wizardOpen} onClose={(done) => closeWizard(done, setWizardOpen)} />
      <ImportWizard open={importWizardOpen} onClose={(done) => closeWizard(done, setImportWizardOpen)} />
    </div>
  );
}

// TODO (#144): Cluster widget KV quant chip.
// Once a backend actually reports a type beyond fp16, add a small chip to the
// loaded-model row in ActivityApp's cluster widget showing the active KV
// quant mode.  The chip should be absent when the mode is fp16 (the default),
// visible for anything else.  The data is already in ClusterWorker
// kv_cache_quant_support and flows through to the model list in
// /api/cluster/backends.  No dead widget today; wait for a real reporter.
