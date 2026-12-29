import { useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, Repeat } from "lucide-react";
import { Dialog, PillButton } from "@/components/look";
import { cn } from "@/lib/utils";
import { PageFrame } from "./PageFrame";
import { CARD, FIELD, MUTED, Note, Row, SectionTitle } from "./parts";
import { rebuild, sortDay, sortRange, sortYesterday, useSorting } from "./sort-store";
import { today } from "./words";

const STEPS = [
  ["Sorted into sessions", "A day is cut where the talk pauses or turns to something else."],
  ["Given a title", "A model names each session and says in a line what it was about."],
  ["Summed up", "On a strong enough controller, what was learned is written down as well."],
];

/** How what is said and done becomes something to look up, and the ways to run it. */
export function HowPage({ admin, onBack }: { admin: boolean; onBack?: () => void }) {
  const { runs, running } = useSorting();
  const [day, setDay] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [asking, setAsking] = useState(false);
  const now = today();
  const good = (d: string) => d !== "" && d <= now;
  const rangeOk = good(from) && (to === "" || (to >= from && to <= now));

  const date = (label: string, value: string, set: (v: string) => void) => (
    <label className="flex items-center gap-2 text-[13px] font-medium">
      <span className={MUTED}>{label}</span>
      <input type="date" aria-label={label} max={now} value={value} onChange={(e) => set(e.target.value)} className={FIELD} />
    </label>
  );

  return (
    <PageFrame title="How it works" icon={Repeat} tone="teal" onBack={onBack}
      line="Everything is kept as it happens. Sorting turns it into sessions you can search and read.">
      <ol className={cn("m-0", CARD)}>
        {STEPS.map(([name, line], i) => (
          <li key={name} className="flex list-none items-start gap-3.5 py-3">
            <span aria-hidden="true" className="flex size-[38px] shrink-0 items-center justify-center rounded-full bg-shell-fill-teal text-sm font-bold text-shell-fill-ink">{i + 1}</span>
            <span className="min-w-0">
              <span className="block text-sm font-semibold">{name}</span>
              <span className={cn("block text-[13px]", MUTED)}>{line}</span>
            </span>
          </li>
        ))}
      </ol>
      {!admin && <Note title="Only an administrator can sort" />}
      {admin && (
        <>
          <SectionTitle>Sort now</SectionTitle>
          <ul className={cn("m-0", CARD)}>
            <Row title="Yesterday" detail="A day already sorted keeps its sessions. Their titles may be written again."
              menu={() => (running ? [] : [{ label: "Sort yesterday", action: () => void sortYesterday() }])}
              end={<PillButton variant="primary" disabled={running} onClick={() => void sortYesterday()}>Sort yesterday</PillButton>} />
            <Row title="One day" end={
              <span className="flex flex-wrap items-center gap-2">
                {date("Choose a day", day, setDay)}
                <PillButton accessibleName="Sort the chosen day" disabled={running || !good(day)} onClick={() => void sortDay(day)}>Sort</PillButton>
              </span>} />
            <li className="list-none py-3">
              <p className="m-0 mb-2 text-sm font-semibold">A range of days</p>
              <div className="flex flex-wrap items-center gap-2">
                {date("First day", from, setFrom)}
                {date("Until today", to, setTo)}
                <PillButton accessibleName="Sort the range of days" disabled={running || !rangeOk} onClick={() => void sortRange(from, to)}>Sort</PillButton>
              </div>
              {from && to && to < from && <p role="alert" className="m-0 mt-2 text-xs text-shell-danger">The first day must not be after the last.</p>}
            </li>
          </ul>
        </>
      )}
      {admin && running && <p role="status" className={cn("m-0 text-[13px]", MUTED)}>Sorting now. Another can start when this one has answered.</p>}
      {admin && runs.length > 0 && (
        <>
          <SectionTitle>Since this window opened</SectionTitle>
          <ul aria-label="Sorting runs" aria-live="polite" className={cn("m-0", CARD)}>
            {runs.map((r) => (
              <Row key={r.id} icon={r.state === "done" ? CheckCircle2 : r.state === "running" ? Clock : AlertTriangle}
                tone={r.state === "done" ? "green" : r.state === "running" ? "blue" : "orange"}
                title={`${r.title}${r.state === "running" ? ", running" : r.state === "failed" ? ", did not finish" : ""}`}
                detail={r.detail} end={<span className={cn("text-xs tabular-nums", MUTED)}>{r.at}</span>} />
            ))}
          </ul>
        </>
      )}
      {admin && (
        <>
          <SectionTitle>Start over</SectionTitle>
          <ul className={cn("m-0", CARD)}>
            <Row title="Rebuild every day" detail="Sorts all kept days again. You are asked first."
              menu={() => (running ? [] : [{ label: "Rebuild every day...", action: () => setAsking(true) }])}
              end={<PillButton danger disabled={running} onClick={() => setAsking(true)}>Rebuild...</PillButton>} />
          </ul>
        </>
      )}
      {asking && (
        <Dialog title="Rebuild every day?" onClose={() => setAsking(false)} actions={
          <>
            <PillButton onClick={() => setAsking(false)}>Cancel</PillButton>
            <PillButton danger disabled={running} onClick={() => { setAsking(false); void rebuild(); }}>Rebuild</PillButton>
          </>}>
          <p className={cn("m-0 text-sm", MUTED)}>
            Every kept day is sorted again. The session list is made anew: session titles, descriptions and numbers are
            replaced. Everything said and done stays as it is.
          </p>
        </Dialog>
      )}
    </PageFrame>
  );
}
