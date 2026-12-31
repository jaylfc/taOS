import { useState } from "react";
import { Bot, MessageSquare, MoreHorizontal } from "lucide-react";
import { GroupHeader, PersonRow, PillButton, RoundButton, useMenu } from "@/components/look";
import { type Agent, type GuestAgent } from "./types";
import { agentName } from "./agent-state";
import { agentMenu, type AgentActions } from "./agent-menu";
import { AgentListRow } from "./AgentListRow";
import type { AgentsData } from "./use-agents-data";
import { CARD, DANGER_TEXT, QUIET_TEXT } from "./look";
import { guestMenu } from "../chat/chat-menu";
import { AgentInfoDialog, type AgentInfo } from "../chat/AgentInfoDialog";

export function NoAgents({ onDeploy }: { onDeploy: () => void }) {
  return (
    <div className="flex shrink-0 flex-col items-center gap-3 px-4 py-8 text-center">
      <Bot aria-hidden="true" size={34} strokeWidth={1.6} className={QUIET_TEXT} />
      <p className="m-0 text-base font-semibold">No agents of your own yet</p>
      <p className={`m-0 max-w-xs text-sm ${QUIET_TEXT}`}>Deploy your first AI agent to start automating tasks on your device.</p>
      <PillButton variant="primary" accessibleName="Deploy agent" onClick={onDeploy}>Deploy Agent</PillButton>
    </div>
  );
}

/** The built-in taOS Agent first, then the person's own agents. */
export function AgentRows({
  data,
  query,
  selected,
  taosSelected,
  onTaos,
  actions,
  busy,
  onMessageGuest,
}: {
  data: AgentsData;
  query: string;
  selected: string | null;
  taosSelected: boolean;
  onTaos: () => void;
  actions: AgentActions;
  busy: Record<string, boolean>;
  /** Left out for a person who may not open these chats. */
  onMessageGuest?: (name: string) => void;
}) {
  const { agents, guests, diskStates, loading, failed, fetchAgents, taosModel } = data;
  const [open, setOpen] = useState(true);
  const [guestsOpen, setGuestsOpen] = useState(true);
  const q = query.trim().toLowerCase();
  const has = (s: string) => !q || s.toLowerCase().includes(q);
  const shown = agents.filter((a) => has(agentName(a)) || has(a.name));
  const shownGuests = guests.filter((g) => has(g.name));
  const taos = useMenu(() => [{ label: "Open", action: onTaos }]);
  return (
    <>
      {failed && (
        <div role="alert" className={`${CARD} mb-2 flex shrink-0 flex-col items-start gap-2 p-3`}>
          <p className={`m-0 text-[13px] font-semibold ${DANGER_TEXT}`}>The agent list could not be read.</p>
          <p className={`m-0 text-[13px] ${QUIET_TEXT}`}>
            {agents.length > 0 ? "This is the list from before." : "Check the connection to your controller."}
          </p>
          <PillButton onClick={() => void fetchAgents()}>Try again</PillButton>
        </div>
      )}
      {has("taOS Agent") && (
        <>
          <PersonRow
            {...taos.bind}
            id="taos-agent"
            name="taOS Agent"
            status="Running · system agent"
            color="#06b6d4"
            icon={Bot}
            title={taosModel ? `taOS Agent, ${taosModel}` : "taOS Agent"}
            selected={taosSelected}
            onClick={onTaos}
          />
          {taos.node}
        </>
      )}
      {loading ? (
        <div aria-busy="true" aria-label="Loading agents" className="flex shrink-0 flex-col gap-2 pt-2">
          {[0, 1, 2].map((i) => (
            <div key={i} aria-hidden="true" className="flex items-center gap-3 px-2.5 py-2">
              <div className="taos-shimmer size-[38px] shrink-0 rounded-full bg-shell-surface-active" />
              <div className="flex flex-1 flex-col gap-2">
                <div className="taos-shimmer h-3 w-32 rounded-full bg-shell-surface-active" />
                <div className="taos-shimmer h-2.5 w-20 rounded-full bg-shell-surface-active" />
              </div>
            </div>
          ))}
        </div>
      ) : (
        agents.length > 0 && (
          <>
            <GroupHeader title="Your agents" count={agents.length} open={open} onOpenChange={setOpen} className="pt-2" />
            <div role="list" aria-label="Agent list" className={open ? "flex shrink-0 flex-col gap-0.5" : "hidden"}>
              {shown.map((agent: Agent) => (
                <div role="listitem" key={agent.name}>
                  <AgentListRow
                    agent={agent}
                    diskState={diskStates[agent.name]}
                    selected={selected === agent.name}
                    onOpen={() => actions.open(agent.name)}
                    menu={() => agentMenu(agent, actions, Boolean(busy[agent.name]))}
                  />
                </div>
              ))}
            </div>
          </>
        )
      )}
      {!loading && shownGuests.length > 0 && (
        <>
          <GroupHeader title="Outside agents" open={guestsOpen} onOpenChange={setGuestsOpen} className="pt-2" />
          <div role="list" aria-label="Outside agents" className={guestsOpen ? "flex shrink-0 flex-col gap-0.5" : "hidden"}>
            {shownGuests.map((guest) => (
              <div role="listitem" key={guest.name}>
                <GuestListRow guest={guest} onMessage={onMessageGuest && (() => onMessageGuest(guest.name))} />
              </div>
            ))}
          </div>
        </>
      )}
      {!loading && q && shown.length === 0 && shownGuests.length === 0 && !has("taOS Agent") && (
        <p className={`m-0 px-2.5 py-3 text-sm ${QUIET_TEXT}`}>No agent has that name.</p>
      )}
    </>
  );
}

function GuestListRow({ guest, onMessage }: { guest: GuestAgent; onMessage?: () => void }) {
  const [info, setInfo] = useState<AgentInfo | null>(null);
  const menu = useMenu(() => guestMenu({
    message: onMessage,
    agentInfo: () => setInfo({ name: guest.name, guest: true }),
  }));
  return (
    <>
      <div className="flex min-w-0 items-center gap-2" {...menu.bind}>
        <PersonRow
          id={guest.name}
          name={guest.name}
          status="Runs outside taOS"
          color="#64748b"
          icon={Bot}
          title={guest.name}
          onClick={onMessage}
          disabled={!onMessage}
          className="flex-1"
        />
        {onMessage && (
          <PillButton icon={MessageSquare} accessibleName={`Message ${guest.name}`} onClick={onMessage}>
            Message
          </PillButton>
        )}
        <RoundButton
          icon={MoreHorizontal} label={`More actions for ${guest.name}`}
          aria-haspopup="menu" onClick={(e) => menu.openFrom(e.currentTarget)}
        />
      </div>
      {menu.node}
      {info && <AgentInfoDialog info={info} onClose={() => setInfo(null)} />}
    </>
  );
}
