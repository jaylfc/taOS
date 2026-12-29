import type { ReactNode } from "react";
import { FileText } from "lucide-react";
import type { Project, ProjectTask } from "@/lib/projects";
import { Avatar, PillButton } from "@/components/look";
import { useProcessStore } from "@/stores/process-store";
import { getApp } from "@/registry/app-registry";
import { hueVar, type Tone } from "@/components/look/tone";
import type { PendingDecision } from "../shell/use-pending-decisions";
import { isWaiting } from "../board/checkApi";
import { ago } from "./ago";
import { useOverview } from "./use-overview";

const STATES: { key: string; words: string; tone: Tone; is: (t: ProjectTask) => boolean }[] = [
  { key: "done", words: "done", tone: "green", is: (t) => t.status === "closed" },
  { key: "work", words: "being worked on", tone: "blue", is: (t) => t.status === "claimed" },
  { key: "ready", words: "ready to start", tone: "grey", is: (t) => t.status === "open" },
];

function Section({ title, children, className }: { title: string; children: ReactNode; className?: string }) {
  return (
    <section aria-label={title} className={className}>
      <h2 className="m-0 mb-1 text-[15px] font-semibold">{title}</h2>
      {children}
    </section>
  );
}

export function Overview({ project, decisions, nameOf, isPerson, onOpenCard, onOpenFiles }: {
  project: Project;
  decisions: PendingDecision[] | null;
  nameOf: (id: string) => string;
  isPerson?: (id: string) => boolean;
  onOpenCard: (id: string) => void;
  onOpenFiles: () => void;
}) {
  const { tasks, failed, files, retry } = useOverview(project.id, project.slug);
  const openWindow = useProcessStore((s) => s.openWindow);
  const openDecisions = () => openWindow("decisions", getApp("decisions")?.defaultSize ?? { w: 640, h: 620 });
  const counts = STATES.map((s) => ({ ...s, n: (tasks ?? []).filter(s.is).length }));
  const total = counts.reduce((sum, c) => sum + c.n, 0);
  const working = (tasks ?? []).filter((t) => t.status === "claimed").slice(0, 8);
  const newest = (files ?? []).filter((f) => !f.is_dir).sort((a, b) => b.modified - a.modified).slice(0, 4);

  return (
    <div className="flex flex-col gap-5">
      {decisions && decisions.length > 0 && (
        <Section title="Waiting for you" className="[&>h2]:sr-only">
          {decisions.slice(0, 3).map((d) => (
            <div key={d.id} className="mb-2 flex flex-wrap items-center gap-3.5 rounded-[20px] bg-shell-surface px-5 py-3.5">
              <Avatar id={d.from_agent} size={40} />
              <div className="min-w-0 flex-1 basis-56">
                <p className="m-0 text-[15px] font-semibold [overflow-wrap:anywhere]">{d.question}</p>
                <p className="m-0 text-[13px] text-shell-text/70">{nameOf(d.from_agent.replace(/^@/, ""))} is waiting for your answer.</p>
              </div>
              <PillButton variant="primary" onClick={openDecisions}>Answer in Decisions</PillButton>
            </div>
          ))}
        </Section>
      )}

      {failed && (
        <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-shell-danger">
          The cards could not be loaded.
          <PillButton onClick={() => void retry()}>Try again</PillButton>
        </div>
      )}
      {tasks === null ? (
        !failed && <p className="m-0 text-sm text-shell-text/70">Loading cards...</p>
      ) : (
        <>
          <div>
            <div aria-hidden="true" className="flex h-2.5 gap-[3px] overflow-hidden rounded-full bg-shell-surface-active">
              {counts.filter((c) => c.n > 0).map((c) => (
                <span key={c.key} style={{ width: `${(c.n / total) * 100}%`, backgroundColor: c.key === "ready" ? undefined : hueVar(c.tone) }} />
              ))}
            </div>
            <ul aria-label="Cards by state" className="m-0 mt-3 flex list-none flex-wrap gap-x-7 gap-y-1 p-0 text-sm text-shell-text/70">
              {counts.map((c) => (
                <li key={c.key} className="flex items-center gap-2">
                  <span aria-hidden="true" className="size-2 rounded-full" style={{ backgroundColor: hueVar(c.tone) }} />
                  <b className="font-semibold tabular-nums text-shell-text">{c.n}</b> {c.words}
                </li>
              ))}
            </ul>
          </div>
          <div className="grid gap-x-11 gap-y-5 [grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr))]">
            <Section title="Being worked on">
              {working.length === 0 ? (
                <p className="m-0 py-2 text-[13px] text-shell-text/70">Nobody is working on anything.</p>
              ) : (
                <ul className="m-0 list-none divide-y divide-shell-border p-0">
                  {working.map((t) => {
                    const who = t.claimed_by ? nameOf(t.claimed_by) : "";
                    const note = (t as ProjectTask & { status_note?: string }).status_note;
                    return (
                      <li key={t.id}>
                        <button type="button" onClick={() => onOpenCard(t.id)} className="flex min-h-14 w-full items-center gap-3.5 py-2 text-left outline-none hover:bg-shell-surface-hover focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent">
                          <Avatar id={t.claimed_by ?? t.id} person={!!t.claimed_by && isPerson?.(t.claimed_by)} size={38} />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-sm font-semibold">{t.title}</span>
                            <span className="block truncate text-[13px] text-shell-text/70">{[who, note || (isWaiting(t) ? "to check" : "")].filter(Boolean).join(", ")}</span>
                          </span>
                          <span className="shrink-0 text-xs tabular-nums text-shell-text/70">{ago(t.updated_at)}</span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </Section>
            <Section title="New files">
              {files === null ? (
                <p className="m-0 py-2 text-[13px] text-shell-text/70">The files are not known.</p>
              ) : newest.length === 0 ? (
                <p className="m-0 py-2 text-[13px] text-shell-text/70">No files yet.</p>
              ) : (
                <ul className="m-0 list-none divide-y divide-shell-border p-0">
                  {newest.map((f) => (
                    <li key={f.path}>
                      <button type="button" onClick={onOpenFiles} className="flex min-h-14 w-full items-center gap-3.5 py-2 text-left outline-none hover:bg-shell-surface-hover focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent">
                        <FileText aria-hidden="true" size={20} className="shrink-0 text-shell-text/70" />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm font-semibold">{f.name}</span>
                          <span className="block text-[13px] text-shell-text/70">{ago(f.modified) === "now" ? "just now" : `${ago(f.modified)} ago`}</span>
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          </div>
        </>
      )}
    </div>
  );
}
