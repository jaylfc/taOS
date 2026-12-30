import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Clock, X } from "lucide-react";
import { GroupCard, PillButton } from "@/components/look";
import { answerProvenance } from "@/lib/decision-answer-provenance";
import { GateGrantDetails } from "@/components/GateGrantDetails";
import type { Decision, DecisionType } from "./types";
import { agentDisplay, answerLabel, lastChange, relativeTime, withdrawnByDisplay } from "./format";
import { DecisionAnswerForm } from "./DecisionAnswerForm";
import { DecisionHistory } from "./DecisionHistory";

const TYPE_LABEL: Record<DecisionType, string> = {
  single_select: "Pick one",
  multi_select: "Pick any",
  approve_deny: "Approve or deny",
  free_text: "Free text",
};

export function DecisionDetail({
  decision,
  onAnswer,
  onAddNote,
}: {
  decision: Decision;
  onAnswer: (id: string, value: string | string[], otherValue?: string, note?: string, deviceRights?: string[]) => Promise<void>;
  onAddNote: (id: string, text: string) => Promise<void>;
}) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [noteText, setNoteText] = useState("");
  const [noteSubmitting, setNoteSubmitting] = useState(false);
  useEffect(() => {
    setError(null);
    setNoteText("");
  }, [decision.id]);

  const notes = decision.notes || [];

  async function submit(value: string | string[], otherValue?: string, note?: string, deviceRights?: string[]) {
    setError(null);
    setSubmitting(true);
    try {
      await onAnswer(decision.id, value, otherValue, note, deviceRights);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not record answer.");
    } finally {
      setSubmitting(false);
    }
  }

  async function submitNote() {
    if (!noteText.trim() || noteSubmitting) return;
    setError(null);
    setNoteSubmitting(true);
    try {
      await onAddNote(decision.id, noteText.trim());
      setNoteText("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not add note.");
    } finally {
      setNoteSubmitting(false);
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
      <GroupCard label="Decision">
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2 text-xs text-shell-text/70">
            <span className="rounded-full bg-accent/10 px-2 py-0.5 font-medium text-accent">{agentDisplay(decision)}</span>
            {decision.priority === "blocking" && <span className="rounded-full bg-amber-500/10 px-2 py-0.5 font-medium text-warning-text">Blocking</span>}
            {decision.project_id && <span className="truncate rounded-full bg-shell-surface-active px-2 py-0.5">{decision.project_id}</span>}
            <span className="ml-auto inline-flex items-center gap-1"><Clock size={11} aria-hidden="true" />{relativeTime(decision.created_at)}</span>
          </div>
          <p className="m-0 text-base font-semibold text-shell-text [overflow-wrap:anywhere]">{decision.question}</p>
          {decision.context && <p className="m-0 text-sm leading-relaxed text-shell-text/70 [overflow-wrap:anywhere]">{decision.context}</p>}
          <span className="text-[11px] uppercase tracking-wide text-shell-text/70">{TYPE_LABEL[decision.type]}</span>
        </div>
      </GroupCard>

      <GateGrantDetails metadata={decision.metadata} />
      {decision.status === "withdrawn" && (
        <div className="flex items-start gap-2 rounded-xl bg-shell-surface px-4 py-3 text-sm">
          <X size={15} className="mt-0.5 shrink-0 text-shell-text/70" aria-hidden="true" />
          <span className="text-shell-text/70 [overflow-wrap:anywhere]">
            Withdrawn by {withdrawnByDisplay(decision)}
            {decision.withdraw_reason ? `: ${decision.withdraw_reason}` : ""}
          </span>
        </div>
      )}

      {decision.status !== "pending" && decision.status !== "withdrawn" && (
        <div className="flex items-center gap-2 rounded-xl bg-shell-surface px-4 py-3 text-sm">
          <CheckCircle2 size={15} className="shrink-0 text-accent" aria-hidden="true" />
          <span className="text-shell-text/70 [overflow-wrap:anywhere]">
            {decision.status === "superseded" ? "Superseded" : answerLabel(decision)}
          </span>
          {decision.answer?.answered_at && <span className="ml-auto shrink-0 text-xs text-shell-text/70">{relativeTime(lastChange(decision))}</span>}
          {decision.status === "answered" && decision.answer?.source === "mirrored_from_chat" && (
            <span className="text-xs text-shell-text/70">{answerProvenance(decision.answer)}</span>
          )}
        </div>
      )}

      {decision.status === "pending" && (
        <DecisionAnswerForm key={decision.id} decision={decision} submitting={submitting} onSubmit={(v, o, n, dr) => void submit(v, o, n, dr)} />
      )}

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-red-500/20 bg-red-500/10 px-3 py-2 text-xs text-shell-danger" role="alert">
          <AlertCircle size={14} className="shrink-0" aria-hidden="true" />
          {error}
        </div>
      )}

      {(notes.length > 0 || decision.status === "pending") && (
        <div className="flex flex-col gap-2">
          <p className="m-0 text-xs font-semibold uppercase tracking-wide text-shell-text/70">Notes</p>
          {notes.length > 0 && (
            <div className="flex flex-col gap-2">
              {notes.map((n) => (
                <div key={n.id} className="rounded-xl bg-shell-surface px-3 py-2 text-sm">
                  <p className="m-0 text-shell-text [overflow-wrap:anywhere]">{n.text}</p>
                  <p className="m-0 mt-1 text-xs text-shell-text/70">{n.author} · {relativeTime(n.created_at)}</p>
                </div>
              ))}
            </div>
          )}
          {decision.status === "pending" && (
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <label className="min-w-0 flex-1">
                <span className="sr-only">Note text</span>
                <input
                  type="text"
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                  placeholder="Add a note"
                  maxLength={500}
                  aria-label="Note text"
                  className="min-h-11 w-full rounded-md border border-shell-border bg-shell-surface px-3 py-2 text-sm text-shell-text placeholder:text-shell-text-tertiary"
                  onKeyDown={(e) => {
                    if (e.key === "Enter") void submitNote();
                  }}
                />
              </label>
              <PillButton disabled={noteSubmitting || !noteText.trim()} onClick={() => void submitNote()} className="self-end sm:self-auto">
                {noteSubmitting ? "Adding..." : "Add note"}
              </PillButton>
            </div>
          )}
        </div>
      )}

      {decision.parent_decision_id && <DecisionHistory decisionId={decision.id} />}
    </div>
  );
}
