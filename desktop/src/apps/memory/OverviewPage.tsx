import { AlertTriangle, Bot, CheckCircle2, Info, Lock, RefreshCw } from "lucide-react";
import { Avatar, RoundButton, type Tone } from "@/components/look";
import { sayWhy } from "./api";
import { overview, type Verdict } from "./overview";
import { PageFrame } from "./PageFrame";
import { CARD, MUTED, Note, Row, SectionTitle, Skeletons } from "./parts";
import type { Page } from "./types";
import { agentLine, agentTitle } from "./use-agents";
import type { MemoryData } from "./use-memory-data";

const HEAD: Record<Verdict, { icon: typeof Info; tone: Tone }> = {
  ok: { icon: CheckCircle2, tone: "green" },
  attention: { icon: AlertTriangle, tone: "orange" },
  limited: { icon: Lock, tone: "blue" },
  unknown: { icon: Info, tone: "grey" },
  loading: { icon: Info, tone: "grey" },
};

/** Is memory working, what needs attention, how much it holds and for whom. */
export function OverviewPage({ data, admin, onPage, onAgent, onBack }: {
  data: MemoryData; admin: boolean; onPage: (page: Page) => void; onAgent: (name: string) => void; onBack?: () => void;
}) {
  const o = overview(data, admin);
  const agents = data.agents.data ?? [];
  const waiting = o.verdict === "loading";
  return (
    <PageFrame name="Overview" title={o.headline} line={o.line} {...HEAD[o.verdict]} onBack={onBack}
      actions={<RoundButton icon={RefreshCw} label="Refresh" onClick={data.refresh} />}>
      {waiting ? <Skeletons label="Looking at the memory service" rows={5} /> : (
        <>
          {o.attention.map((a) => {
            const unread = a.id === "stats" || a.id === "catalog";
            return (
              <Note key={a.id} tone={a.tone} title={a.title} detail={a.detail} button={unread ? "Try again" : "Look"}
                onPress={unread ? data.refresh : () => onPage(a.page)} />
            );
          })}
          <ul aria-label="What memory holds" className="m-0 divide-y divide-shell-border p-0">
            {o.figures.map((f) => (
              <li key={f.id} className="flex min-h-[60px] list-none items-center gap-3.5 py-3">
                <Avatar id={f.id} icon={f.icon} color={f.tone} />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold">{f.label}</span>
                  <span className={`block text-xs ${MUTED}`}>{f.note}</span>
                </span>
                <span className={/^\d/.test(f.value) ? "text-xl font-semibold tabular-nums" : `text-sm ${MUTED}`}>{f.value}</span>
              </li>
            ))}
          </ul>
          <SectionTitle>Who it remembers for</SectionTitle>
          <ul aria-label="Who it remembers for" className={`m-0 ${CARD}`}>
            {agents.slice(0, 5).map((a) => (
              <Row key={a.name} id={a.name} icon={Bot} color={a.color} title={agentTitle(a)} detail={agentLine(a)}
                label={agentTitle(a)}
                onPress={admin ? () => onAgent(a.name) : undefined}
                menu={admin ? () => [{ label: `Open ${agentTitle(a)}`, action: () => onAgent(a.name) }] : undefined} />
            ))}
            {agents.length > 5 && <Row title={`All ${agents.length} agents`} onPress={() => onPage("agents")} />}
            {agents.length === 0 && (
              <Row icon={Bot} tone="grey"
                title={data.agents.error ? "The agents could not be read" : data.agents.loading ? "Looking..." : "No agent yet"}
                detail={data.agents.error ? sayWhy(data.agents.error)
                  : data.agents.loading ? undefined : "Add an agent in the Agents app and it is listed here."} />
            )}
          </ul>
        </>
      )}
    </PageFrame>
  );
}
