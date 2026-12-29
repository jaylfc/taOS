import { useEffect, useRef } from "react";
import { Bot, Check, ChevronLeft } from "lucide-react";
import { PillButton, Toggle, useMenu } from "@/components/look";
import { cn } from "@/lib/utils";
import { sayWhy } from "./api";
import { PageFrame } from "./PageFrame";
import { CARD, MUTED, Note, Row, SectionTitle, Skeletons } from "./parts";
import type { Agent } from "./types";
import { agentLine, agentTitle, LAYERS, type AgentsState } from "./use-agents";
import type { Read } from "./use-read";
import { useWidth } from "./use-width";
import { title } from "./words";

function Choice({ label, checked, disabled, onPick }: {
  label: string; checked: boolean; disabled: boolean; onPick: () => void;
}) {
  const menu = useMenu(() => (disabled ? [] : [{ label: `Use ${label}`, action: onPick }]));
  return (
    <button type="button" role="radio" aria-checked={checked} disabled={disabled} onClick={onPick} {...menu.bind}
      className="flex min-h-12 w-full items-center gap-3 text-left text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent disabled:opacity-60">
      <span className="flex-1">{label}</span>
      {checked && <Check aria-hidden="true" size={18} className="text-accent-strong" />}
      {menu.node}
    </button>
  );
}

function Detail({ agent, state, onBack, beside }: {
  agent: Agent; state: AgentsState; onBack: () => void; beside: boolean;
}) {
  const { config, schema, saving, save } = state;
  const stored = config.data;
  const strategy = typeof stored?.strategy === "string" ? stored.strategy : "";
  const set = Array.isArray(stored?.layers) ? stored.layers.map(String) : [];
  // the choices are the service's own; the stored one stays on the list
  const ids = [...(schema.data?.properties?.default_strategy?.enum ?? [])];
  if (strategy && !ids.includes(strategy)) ids.push(strategy);
  const locked = saving || config.loading || !!config.error;

  const toggle = (id: string, on: boolean) => {
    const order = LAYERS.map((l) => l.id);
    const at = (x: string) => (order.includes(x) ? order.indexOf(x) : order.length);
    const next = on ? [...set, id] : set.filter((x) => x !== id);
    void save("layers", next.sort((a, b) => at(a) - at(b)));
  };

  return (
    <section aria-label={`Memory of ${agentTitle(agent)}`} className="flex min-w-0 flex-1 flex-col items-start gap-4">
      {!beside && <PillButton icon={ChevronLeft} onClick={onBack}>All agents</PillButton>}
      <h2 className="m-0 w-full truncate text-xl font-bold">{agentTitle(agent)}</h2>
      {config.error && (
        <Note tone="danger" title="These settings could not be read, so they cannot be changed" detail={sayWhy(config.error)}
          button="Try again" onPress={config.reload} />
      )}
      {config.loading && !stored && <Skeletons label="Loading these settings" rows={3} />}
      {stored && !config.error && (
        <>
          <SectionTitle>Strategy</SectionTitle>
          {schema.error && <Note tone="warning" title="The other strategies could not be read" detail={sayWhy(schema.error)}
            button="Try again" onPress={schema.reload} />}
          {ids.length > 0 && (
            <div role="radiogroup" aria-label="Strategy" className={CARD}>
              {ids.map((id) => (
                <Choice key={id} label={title(id)} checked={strategy === id} disabled={locked}
                  onPick={() => { if (id !== strategy) void save("strategy", id); }} />
              ))}
            </div>
          )}
          <SectionTitle>What it keeps</SectionTitle>
          <ul className={cn("m-0", CARD)}>
            {LAYERS.map((l) => (
              <Row key={l.id} title={l.title} detail={l.detail}
                menu={() => (locked ? [] : [{ label: set.includes(l.id) ? `Stop keeping ${l.title}` : `Keep ${l.title}`,
                  action: () => toggle(l.id, !set.includes(l.id)) }])}
                end={<Toggle label={l.title} checked={set.includes(l.id)} disabled={locked} onChange={(on) => toggle(l.id, on)} />} />
            ))}
          </ul>
          <p className={cn("m-0 text-xs", MUTED)}>
            {set.length === 0 && "Nothing has been chosen yet. "}
            These choices are kept for this agent. The memory service does not act on them yet.
          </p>
        </>
      )}
    </section>
  );
}

/** What each agent has and how it is set. */
export function AgentsPage({ state, agents, admin, compact, onBack }: {
  state: AgentsState; agents: Read<Agent[]>; admin: boolean; compact: boolean; onBack?: () => void;
}) {
  const rows = agents.data ?? [];
  const chosen = admin ? rows.find((a) => a.name === state.name) : undefined;
  const { ref: room, width } = useWidth();
  const beside = !compact && (width === 0 || width >= 760);
  const first = rows[0]?.name;
  useEffect(() => {
    // read from the box: this runs before the measured width has been drawn
    const wide = !compact && !(room.current && room.current.clientWidth > 0 && room.current.clientWidth < 760);
    if (wide && admin && !chosen && first) state.choose(first);
  }, [compact, room, width, admin, chosen, first, state]);

  const last = useRef("");
  const column = useRef<HTMLUListElement>(null);
  useEffect(() => {
    if (chosen) { last.current = chosen.name; return; }
    if (!last.current) return;
    column.current?.querySelector<HTMLElement>(`[data-agent="${CSS.escape(last.current)}"] button`)?.focus();
    last.current = "";
  }, [chosen]);

  return (
    <div ref={room} className="flex min-h-0 min-w-0 flex-1">
    <PageFrame title="Agents" line="What each agent keeps in memory, and how." icon={Bot} tone="orange"
      width={beside && admin ? 960 : 720} head={!(compact && chosen)} said={state.said} onBack={onBack}>
      {!admin && <Note title="Only an administrator sees how an agent is set" />}
      {agents.error && (
        <Note tone="danger" title={agents.data ? "This list may be old" : "The agents could not be read"}
          detail={sayWhy(agents.error)} button="Try again" onPress={agents.reload} />
      )}
      {agents.loading && !agents.data && <Skeletons label="Loading agents" rows={3} />}
      {agents.data && rows.length === 0 && (
        <div className="px-4 py-12 text-center">
          <p className="m-0 text-sm font-semibold">No agent yet</p>
          <p className={cn("m-0 mt-1 text-[13px]", MUTED)}>Add an agent in the Agents app. What it keeps is set here.</p>
        </div>
      )}
      <div className="flex w-full items-start gap-6">
        {rows.length > 0 && (beside || !chosen) && (
          <ul ref={column} aria-label="Agents" className={cn("m-0 p-0", CARD, "px-[18px]", beside && admin && "w-[300px] shrink-0")}>
            {rows.map((a) => (
              <Row key={a.name} data={{ "data-agent": a.name }} id={a.name} icon={Bot} color={a.color}
                title={agentTitle(a)} detail={agentLine(a, state.lines[a.name])} label={agentTitle(a)}
                chosen={beside && chosen?.name === a.name} opens={!beside}
                onPress={admin ? () => state.choose(a.name) : undefined}
                menu={admin ? () => [{ label: `Open ${agentTitle(a)}`, action: () => state.choose(a.name) }] : undefined} />
            ))}
          </ul>
        )}
        {chosen && <Detail key={chosen.name} agent={chosen} state={state} beside={beside} onBack={() => state.choose("")} />}
      </div>
    </PageFrame>
    </div>
  );
}
