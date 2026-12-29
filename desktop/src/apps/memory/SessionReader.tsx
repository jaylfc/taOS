import { useEffect, useMemo, useRef } from "react";
import { ChevronLeft, X } from "lucide-react";
import { avatarColor, PillButton, useMenu } from "@/components/look";
import { cn } from "@/lib/utils";
import { sayWhy } from "./api";
import { CARD, MUTED, Note, Skeletons } from "./parts";
import type { Agent, SessionLines } from "./types";
import { agentTitle } from "./use-agents";
import type { Read } from "./use-read";
import { clock, dayName, shown, span, title } from "./words";

const LINE_LIMIT = 100;

interface Event {
  who: string; agent: string; time: string; text: string;
}

/** One archive line as words. A line that cannot be read is said so, never shown raw. */
export function readLine(line: unknown, agents: Agent[]): Event {
  let e: Record<string, unknown> = {};
  try {
    const parsed = typeof line === "string" ? JSON.parse(line) : line;
    if (parsed && typeof parsed === "object") e = parsed as Record<string, unknown>;
  } catch { /* said below */ }
  const data = (e.data && typeof e.data === "object" ? e.data : {}) as Record<string, unknown>;
  const words = ["content", "text", "msg", "query", "body"].map((k) => data[k]).find((v) => typeof v === "string" && v)
    ?? e.summary;
  const agent = typeof e.agent_name === "string" ? e.agent_name : "";
  const kind = typeof e.event_type === "string" ? title(e.event_type) : "";
  return {
    who: agent ? agentTitle(agents.find((a) => a.name === agent) ?? { name: agent }) : kind || "Event",
    agent,
    time: clock(e.timestamp),
    text: shown(words) || "Nothing readable in this event.",
  };
}

function EventRow({ event }: { event: Event }) {
  const menu = useMenu(() => (navigator.clipboard
    ? [{ label: "Copy the words", action: () => void navigator.clipboard.writeText(event.text) }] : []));
  return (
    <li className="list-none py-3" {...menu.bind}>
      <div className="flex items-baseline gap-3">
        <span className="min-w-0 flex-1 text-[13px] font-semibold [overflow-wrap:anywhere]"
          style={event.agent ? { color: `var(--color-shell-hue-${avatarColor(event.agent)})` } : undefined}>
          {event.who}
        </span>
        <span className={cn("shrink-0 text-xs tabular-nums", MUTED)}>{event.time}</span>
      </div>
      <p className="m-0 mt-0.5 select-text whitespace-pre-wrap text-sm [overflow-wrap:anywhere]">{event.text}</p>
      {menu.node}
    </li>
  );
}

/** One session: what it was about, then each event in the order it happened. */
export function SessionReader({ read, agents, beside, onClose }: {
  read: Read<SessionLines>; agents: Agent[]; beside: boolean; onClose: () => void;
}) {
  const s = read.data;
  const lines = Array.isArray(s?.archive_lines) ? s.archive_lines : [];
  const events = useMemo(() => lines.slice(0, LINE_LIMIT).map((l) => readLine(l, agents)),
    [s, agents]); // eslint-disable-line react-hooks/exhaustive-deps
  const head = useRef<HTMLHeadingElement>(null);
  const ready = !!s;
  useEffect(() => {
    if (ready) head.current?.focus({ preventScroll: true });
  }, [ready]);
  const meta = s ? [[dayName(s.date), span(s), s.duration_str].filter(Boolean).join(", "), s.category].filter(Boolean).join(" · ") : "";

  return (
    <section aria-label="Session" className="flex min-w-0 flex-1 flex-col items-start gap-4">
      <PillButton icon={beside ? X : ChevronLeft} onClick={onClose}>{beside ? "Close" : "All sessions"}</PillButton>
      {s && (
        <div className="w-full">
          <h2 ref={head} tabIndex={-1} className="m-0 text-xl font-bold outline-none [overflow-wrap:anywhere]">
            {shown(s.topic) || "Untitled session"}
          </h2>
          <p className={cn("m-0 text-[13px]", MUTED)}>{meta}</p>
          {s.description && <p className={cn("m-0 mt-3 text-sm [overflow-wrap:anywhere]", MUTED)}>{shown(s.description)}</p>}
        </div>
      )}
      {read.error && (
        <Note tone="danger" title="This session could not be read" detail={sayWhy(read.error)} button="Try again"
          onPress={read.reload} />
      )}
      {read.loading && !s && <Skeletons label="Loading the session" rows={3} />}
      {s && events.length === 0 && <p className={cn("m-0 text-sm", MUTED)}>Nothing is kept for this session.</p>}
      {events.length > 0 && (
        <ol aria-label="Events" className={cn("m-0", CARD)}>
          {events.map((e, i) => <EventRow key={i} event={e} />)}
        </ol>
      )}
      {lines.length >= LINE_LIMIT && <p className={cn("m-0 text-xs", MUTED)}>Only the first {LINE_LIMIT} events are shown.</p>}
    </section>
  );
}
