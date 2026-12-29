import { useEffect, useRef, useState } from "react";
import { Calendar } from "lucide-react";
import { PillButton, SearchField, Segmented } from "@/components/look";
import { cn } from "@/lib/utils";
import { sayWhy } from "./api";
import { MonthGrid } from "./MonthGrid";
import { PageFrame } from "./PageFrame";
import { CARD, MUTED, Note, Row, Skeletons } from "./parts";
import { SessionReader } from "./SessionReader";
import type { Agent, Session } from "./types";
import type { Sessions } from "./use-sessions";
import { dayName, plural, shown, span } from "./words";

const SEARCH_LIMIT = 20;

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => setWidth(el.clientWidth));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  return { ref, width };
}

/** Choose a day or search, then open one and read it. Wide enough, the list
 *  stays beside what is read; otherwise the reading takes the page. */
export function SessionsPage({ sessions: v, agents, compact, onBack }: {
  sessions: Sessions; agents: Agent[]; compact: boolean; onBack?: () => void;
}) {
  const { ref, width } = useWidth();
  const reading = v.open > 0;
  const beside = !compact && width >= 1000;
  const two = !compact && width >= 700 && !(beside && reading);
  const rows = v.rows.data ?? [];
  const heading = v.query
    ? v.rows.data ? plural(rows.length, "match", "matches") : "Search"
    : dayName(v.date);

  // the row that was read takes the focus again when the reading is closed
  const last = useRef(0);
  useEffect(() => {
    if (v.open) { last.current = v.open; return; }
    if (last.current) ref.current?.querySelector<HTMLElement>(`[data-session="${last.current}"] button`)?.focus();
    last.current = 0;
  }, [v.open, ref]);

  const row = (s: Session) => {
    const name = shown(s.topic) || "Untitled session";
    const when = v.query ? [dayName(s.date), span(s)].filter(Boolean).join(", ") : span(s);
    return (
      <ul key={s.id} data-session={s.id} className="m-0 list-none p-0">
        <Row title={name} detail={[when, s.category, shown(s.description, 300)].filter(Boolean).join(" · ")}
          chosen={v.open === s.id} onPress={() => v.setOpen(s.id)}
          menu={() => [
            { label: `Read ${name}`, action: () => v.setOpen(s.id) },
            ...(v.query && s.date ? [{ label: "Show its day", action: () => v.showDay(s.date!) }] : []),
          ]} />
      </ul>
    );
  };

  return (
    <PageFrame title="Sessions" line="What was talked about and done, by day. Times are UTC." icon={Calendar} tone="purple"
      width={beside && reading ? 1240 : 880} head={!(compact && reading)} onBack={onBack}>
      <div ref={ref} onKeyDown={(e) => {
        if (e.key === "Escape" && reading && !e.defaultPrevented) { e.preventDefault(); e.stopPropagation(); v.setOpen(0); }
      }} className="flex w-full flex-col gap-4">
        {(!reading || beside) && (
          <form role="search" className="flex gap-3" onSubmit={(e) => { e.preventDefault(); v.search(); }}>
            <SearchField className="flex-1" label="Search sessions" placeholder="Search sessions" value={v.typed}
              onChange={v.type} />
            <PillButton type="submit" disabled={!v.typed.trim()} className={compact ? "sr-only" : undefined}>Search</PillButton>
          </form>
        )}
        {(!reading || beside) && !v.query && (
          <Segmented label="View" value={v.view} onPick={v.setView}
            options={[{ id: "calendar", label: "Calendar" }, { id: "list", label: "List" }]} />
        )}
        <div className="flex w-full items-start gap-6">
          {(!reading || beside) && (
            <div className={cn("flex min-w-0 gap-5", two ? "flex-1 flex-row items-start" : "flex-col",
              beside && reading ? "w-[380px] shrink-0" : "flex-1")}>
              {v.view === "calendar" && !v.query && (
                <div className={two ? "w-[300px] shrink-0" : "w-full"}>
                  <MonthGrid selected={v.date} onPick={v.showDay} />
                </div>
              )}
              <div className="flex min-w-0 flex-1 flex-col gap-2 self-stretch">
                <div className="flex min-h-9 items-center gap-3">
                  <h2 aria-live="polite" className="m-0 min-w-0 flex-1 text-[15px] font-semibold">{heading}</h2>
                  {v.query && <PillButton onClick={v.clear}>Clear</PillButton>}
                </div>
                {v.rows.error && (
                  <Note tone={v.rows.data ? "warning" : "danger"}
                    title={v.rows.data ? "This list may be old" : "The sessions could not be read"}
                    detail={sayWhy(v.rows.error)} button="Try again" onPress={v.rows.reload} />
                )}
                {v.rows.loading && !v.rows.data && <Skeletons label="Loading sessions" rows={3} />}
                {v.rows.data && rows.length === 0 && !v.rows.error && (
                  <div className="px-4 py-8 text-center">
                    <p className="m-0 text-sm font-semibold">{v.query ? "Nothing found" : "No sessions on this day"}</p>
                    <p className={cn("m-0 mt-1 text-[13px]", MUTED)}>
                      {v.query ? "Try other words. Titles and descriptions are searched."
                        : "Choose another day. A day appears here once it has been sorted."}
                    </p>
                  </div>
                )}
                {rows.length > 0 && <div className={CARD}>{rows.map(row)}</div>}
                {v.query && rows.length >= SEARCH_LIMIT && (
                  <p className={cn("m-0 text-xs", MUTED)}>The first {SEARCH_LIMIT} matches are shown.</p>
                )}
              </div>
            </div>
          )}
          {reading && (
            <SessionReader key={v.open} read={v.reader} agents={agents} beside={beside} onClose={() => v.setOpen(0)} />
          )}
        </div>
      </div>
    </PageFrame>
  );
}
