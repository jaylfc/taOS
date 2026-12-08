import { useState, useEffect, useCallback, useRef } from "react";
import { answerProvenance } from "@/lib/decision-answer-provenance";
import {
  Inbox,
  Sparkles,
  Clock,
  AlertTriangle,
  Check,
  X,
  CheckCircle2,
  AlertCircle,
  History,
  ShieldQuestion,
  KeyRound,
} from "lucide-react";
import { Button, Textarea } from "@/components/ui";
import { ConsentActions } from "@/components/ConsentActions";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOsEvents } from "@/hooks/use-os-events";
import { GateGrantDetails } from "@/components/GateGrantDetails";

type DecisionType =
  | "single_select"
  | "multi_select"
  | "approve_deny"
  | "free_text";

type DecisionStatus = "pending" | "answered" | "expired" | "superseded" | "withdrawn";

interface DecisionOption {
  label: string;
  value: string;
  recommended?: boolean;
  rationale?: string;
}

interface DecisionAnswer {
  value: string | string[];
  answered_by?: string;
  reported_by?: string;
  answered_at?: number;
  source?: string;
  other_value?: string | null;
  note?: string | null;
}

interface DecisionNote {
  id: string;
  text: string;
  author: string;
  source: string;
  created_at: number | string;
}

interface Decision {
  id: string;
  from_agent: string;
  project_id: string | null;
  question: string;
  type: DecisionType;
  options: DecisionOption[];
  context?: string | null;
  priority: "normal" | "blocking";
  status: DecisionStatus;
  answer?: DecisionAnswer | null;
  created_at: number | string;
  deadline?: number | null;
  // The decision this one supersedes (L1). Present on a revision; absent on an
  // original. When set, the supersession lineage can be walked via the history
  // endpoint.
  parent_decision_id?: string | null;
  notes?: DecisionNote[];
  // Set when the asker withdrew the decision as moot before it was answered.
  withdraw_reason?: string | null;
  withdrawn_at?: number | null;
  withdrawn_by?: string | null;
  // Grant-bearing metadata for a server-raised gate decision (tsk-mul5pa).
  metadata?: Record<string, unknown> | null;
}

// A pending external-agent access request (consent loop). Surfaced here as an
// audit/manager view alongside decisions; the inline Allow/Deny reuses the same
// ConsentActions as the bell + toast.
interface AuthRequest {
  id: string;
  identity_claim: string;
  framework: string;
  requested_scopes: string[];
  reason?: string;
  created_ts?: string;
  project_id?: string;
  duration_secs?: number;
  human_duration?: string;
}

// A pending scope request from an ALREADY-REGISTERED agent asking for more
// scopes on its own identity (GET /api/agents/scope-requests). A different
// collection from AuthRequest: approving adds grants to the existing
// canonical_id and mints nothing.
interface ScopeRequest {
  id: string;
  canonical_id: string;
  agent_display_name?: string;
  requested_scopes: string[];
  project_id?: string | null;
  reason?: string;
  created_ts?: string;
}

// created_at is stored as an epoch-seconds REAL on the backend, but the API
// may also serialise ISO strings; normalise both to milliseconds.
function toMillis(ts: number | string): number {
  if (typeof ts === "number") return ts < 1e12 ? ts * 1000 : ts;
  const parsed = Date.parse(ts);
  return Number.isNaN(parsed) ? Date.now() : parsed;
}

function relativeTime(ts: number | string): string {
  const diff = Date.now() - toMillis(ts);
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

const TYPE_LABEL: Record<DecisionType, string> = {
  single_select: "Pick one",
  multi_select: "Pick any",
  approve_deny: "Approve / Deny",
  free_text: "Free text",
};

function AgentBadge({ agent }: { agent: string }) {
  const handle = agent.startsWith("@") ? agent : `@${agent}`;
  return (
    <span className="inline-flex items-center rounded-full bg-accent/10 px-2 py-0.5 text-xs font-medium text-accent">
      {handle}
    </span>
  );
}

function PriorityBadge({ priority }: { priority: Decision["priority"] }) {
  if (priority !== "blocking") return null;
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-400">
      <AlertTriangle size={11} className="shrink-0" />
      Blocking
    </span>
  );
}

function RecommendedTag() {
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-accent/15 px-2 py-0.5 text-[11px] font-semibold text-accent">
      <Sparkles size={10} className="shrink-0" />
      Recommended
    </span>
  );
}

/** A single selectable option button shared by single/multi select. */
function OptionRow({
  option,
  selected,
  onClick,
  disabled,
}: {
  option: DecisionOption;
  selected: boolean;
  onClick: () => void;
  disabled: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={selected}
      className={[
        "flex w-full flex-col gap-1 rounded-lg border px-3.5 py-2.5 text-left transition-colors",
        "disabled:cursor-not-allowed disabled:opacity-60",
        selected
          ? "border-accent bg-accent/10 ring-1 ring-accent"
          : option.recommended
            ? "border-accent/40 bg-shell-surface hover:border-accent"
            : "border-shell-border bg-shell-surface hover:border-shell-border-strong",
      ].join(" ")}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-sm font-medium text-shell-text">
          {selected && <Check size={14} className="shrink-0 text-accent" />}
          {option.label}
        </span>
        {option.recommended && <RecommendedTag />}
      </div>
      {option.rationale && (
        <span className="text-xs text-shell-text-tertiary">{option.rationale}</span>
      )}
    </button>
  );
}

function DecisionCard({
  decision,
  onAnswer,
  onAddNote,
}: {
  decision: Decision;
  onAnswer: (id: string, value: string | string[], otherValue?: string, note?: string) => Promise<void>;
  onAddNote?: (id: string, text: string) => Promise<void>;
}) {
  const [multi, setMulti] = useState<string[]>([]);
  const [singleSelected, setSingleSelected] = useState<string | null>(null);
  const [otherSelected, setOtherSelected] = useState(false);
  const [text, setText] = useState("");
  const [otherText, setOtherText] = useState("");
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [noteText, setNoteText] = useState("");
  const [noteSubmitting, setNoteSubmitting] = useState(false);

  async function submit(value: string | string[]) {
    setError(null);
    setSubmitting(true);
    try {
      await onAnswer(decision.id, value, otherText.trim() || undefined, note.trim() || undefined);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not record answer.");
    } finally {
      setSubmitting(false);
    }
  }

  async function submitNote() {
    if (!onAddNote || !noteText.trim() || noteSubmitting) return;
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

  function toggleMulti(value: string) {
    if (value === "__other__") {
      setOtherSelected((prev) => !prev);
      return;
    }
    setMulti((prev) =>
      prev.includes(value) ? prev.filter((v) => v !== value) : [...prev, value],
    );
  }

  return (
    <li className="flex flex-col gap-3 rounded-xl border border-shell-border bg-shell-bg-deep p-4">
      <div className="flex flex-wrap items-center gap-2">
        <AgentBadge agent={decision.from_agent} />
        <PriorityBadge priority={decision.priority} />
        {decision.project_id && (
          <span className="truncate rounded-full bg-shell-surface px-2 py-0.5 text-xs text-shell-text-secondary">
            {decision.project_id}
          </span>
        )}
        <span className="ml-auto flex items-center gap-1 text-xs text-shell-text-tertiary">
          <Clock size={11} className="shrink-0" />
          {relativeTime(decision.created_at)}
        </span>
      </div>

      <div className="flex flex-col gap-1">
        <p className="text-sm font-semibold text-shell-text">{decision.question}</p>
      <GateGrantDetails metadata={decision.metadata} />
      {decision.context && (
        <p className="text-xs leading-relaxed text-shell-text-secondary">
          {decision.context}
        </p>
      )}
      {(decision.notes || []).length > 0 && (
        <div className="flex flex-col gap-1 border-l border-shell-border pl-3">
          {(decision.notes || []).map((n) => (
            <div key={n.id} className="flex flex-col gap-0.5 text-xs">
              <span className="text-shell-text-secondary">{n.text}</span>
              <span className="text-shell-text-tertiary">
                {n.author} · {relativeTime(n.created_at)}
              </span>
            </div>
          ))}
        </div>
      )}
      <span className="mt-0.5 text-[11px] uppercase tracking-wide text-shell-text-tertiary">
        {TYPE_LABEL[decision.type]}
      </span>
    </div>

      {decision.type === "single_select" && (
        <div className="flex flex-col gap-2">
          {decision.options.map((opt) => (
            <OptionRow
              key={opt.value}
              option={opt}
              selected={singleSelected === opt.value}
              disabled={submitting}
              onClick={() => setSingleSelected(opt.value)}
            />
          ))}
          <OptionRow
            option={{label: "Other", value: "__other__"}}
            selected={singleSelected === "__other__"}
            disabled={submitting}
            onClick={() => setSingleSelected("__other__")}
          />
          {singleSelected === "__other__" && (
            <Textarea
              value={otherText}
              onChange={(e) => setOtherText(e.target.value)}
              placeholder="Type your answer..."
              rows={2}
              maxLength={20000}
              aria-label="Other answer"
              className="resize-none bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary"
            />
          )}
          <input
            type="text"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Add a note (optional)"
            maxLength={500}
            aria-label="Answer note"
            className="bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary rounded-md px-3 py-2 text-sm"
          />
          {singleSelected && (
            <div className="flex justify-end">
              <Button
                type="button"
                disabled={submitting || (singleSelected === "__other__" && otherText.trim().length === 0)}
                onClick={() => submit(singleSelected === "__other__" ? "" : singleSelected)}
                className="min-w-[100px]"
              >
                {submitting ? "Saving..." : "Submit"}
              </Button>
            </div>
          )}
        </div>
      )}

      {decision.type === "multi_select" && (
        <div className="flex flex-col gap-2">
          {decision.options.map((opt) => (
            <OptionRow
              key={opt.value}
              option={opt}
              selected={multi.includes(opt.value)}
              disabled={submitting}
              onClick={() => toggleMulti(opt.value)}
            />
          ))}
          <OptionRow
            option={{label: "Other", value: "__other__"}}
            selected={otherSelected}
            disabled={submitting}
            onClick={() => toggleMulti("__other__")}
          />
          {otherSelected && (
            <Textarea
              value={otherText}
              onChange={(e) => setOtherText(e.target.value)}
              placeholder="Type your other answer..."
              rows={2}
              maxLength={20000}
              aria-label="Other answer"
              className="resize-none bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary"
            />
          )}
          <input
            type="text"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Add a note (optional)"
            maxLength={500}
            aria-label="Answer note"
            className="bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary rounded-md px-3 py-2 text-sm"
          />
          <div className="flex justify-end">
            <Button
              type="button"
              disabled={submitting || (multi.length === 0 && !otherSelected)}
              onClick={() => submit(multi)}
              className="min-w-[100px]"
            >
              {submitting ? "Saving..." : "Submit"}
            </Button>
          </div>
        </div>
      )}

      {decision.type === "approve_deny" && (
        <div className="flex gap-2">
          <Button
            type="button"
            disabled={submitting}
            onClick={() => submit("approve")}
            className="flex-1 gap-1.5"
          >
            <Check size={15} />
            Approve
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={submitting}
            onClick={() => submit("deny")}
            className="flex-1 gap-1.5"
          >
            <X size={15} />
            Deny
          </Button>
        </div>
      )}

      {decision.type === "free_text" && (
        <div className="flex flex-col gap-2">
          <Textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Type your answer..."
            rows={3}
            maxLength={20000}
            aria-label="Answer"
            className="resize-none bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary"
          />
          <div className="flex justify-end">
            <Button
              type="button"
              disabled={submitting || text.trim().length === 0}
              onClick={() => submit(text.trim())}
              className="min-w-[100px]"
            >
              {submitting ? "Saving..." : "Submit"}
            </Button>
          </div>
        </div>
      )}

      {error && (
        <div
          className="flex items-center gap-2 rounded-lg border border-red-500/20 bg-red-500/10 px-3 py-2 text-xs text-red-400"
          role="alert"
        >
          <AlertCircle size={14} className="shrink-0" />
          {error}
        </div>
      )}
      {onAddNote && (
        <div className="flex gap-2">
          <input
            type="text"
            value={noteText}
            onChange={(e) => setNoteText(e.target.value)}
            placeholder="Add a note..."
            maxLength={500}
            aria-label="Note text"
            className="flex-1 bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary rounded-md px-3 py-2 text-sm"
            onKeyDown={(e) => {
              if (e.key === "Enter") submitNote();
            }}
          />
          <Button
            type="button"
            disabled={noteSubmitting || !noteText.trim()}
            onClick={submitNote}
          >
            {noteSubmitting ? "Adding..." : "Add note"}
          </Button>
        </div>
      )}
    </li>
  );
}

// The list endpoint returns { items: [...] }; tolerate a bare array too.
function asDecisionList(data: unknown): Decision[] {
  if (Array.isArray(data)) return data as Decision[];
  if (data && Array.isArray((data as { items?: unknown }).items)) {
    return (data as { items: Decision[] }).items;
  }
  return [];
}

function answerLabel(decision: Decision): string {
  const value = decision.answer?.value;
  if (value == null) return "—";
  const values = Array.isArray(value) ? value : [value];
  const labels = values.map((v) => {
    const opt = decision.options.find((o) => o.value === v);
    return opt ? opt.label : v;
  });
  let text = labels.join(", ");
  if (decision.answer?.note) {
    text = `${text} (${decision.answer.note})`;
  }
  return text;
}

/** Expandable supersession lineage for a revised decision. Fetches the chain
 * lazily on first expand so the archive list does not issue a request per card.
 * The endpoint returns the chain oldest first. */
function HistoryTrail({ decisionId }: { decisionId: string }) {
  const [open, setOpen] = useState(false);
  const [chain, setChain] = useState<Decision[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Guard against a state update after the card unmounts mid-fetch (an archive
  // card can unmount on a tab switch or list refresh while /history is still in
  // flight).
  const aliveRef = useRef(true);
  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  async function toggle() {
    if (open) {
      setOpen(false);
      return;
    }
    setOpen(true);
    if (chain || loading) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/decisions/${decisionId}/history`);
      if (!res.ok) throw new Error("Could not load history.");
      const items = asDecisionList(await res.json());
      if (aliveRef.current) setChain(items);
    } catch (e) {
      if (aliveRef.current) {
        setError(e instanceof Error ? e.message : "Could not load history.");
      }
    } finally {
      if (aliveRef.current) setLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-1.5">
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        className="flex items-center gap-1 self-start text-xs font-medium text-shell-text-secondary transition-colors hover:text-shell-text"
      >
        <History size={12} className="shrink-0" />
        {open ? "Hide history" : "View history"}
      </button>
      {open && (
        <div className="flex flex-col gap-1.5 border-l border-shell-border pl-3">
          {loading && (
            <p className="text-xs text-shell-text-tertiary">Loading history...</p>
          )}
          {error && (
            <p className="text-xs text-red-400" role="alert">
              {error}
            </p>
          )}
          {chain && chain.length > 0 && (
            <ol className="flex flex-col gap-1.5" data-testid="decision-history">
              {chain.map((d, i) => (
                <li key={d.id} className="flex flex-col gap-0.5 text-xs">
                  <span className="flex items-start gap-1.5 text-shell-text-secondary">
                    <span className="shrink-0 text-shell-text-tertiary">{i + 1}.</span>
                    {d.question}
                  </span>
                  <span className="pl-4 text-shell-text-tertiary">
                    {d.status === "superseded"
                      ? "superseded"
                      : d.status === "withdrawn"
                        ? "withdrawn"
                        : answerLabel(d)}
                    {" · "}
                    {relativeTime(d.answer?.answered_at ?? d.created_at)}
                  </span>
                </li>
              ))}
            </ol>
          )}
          {chain && chain.length === 0 && !loading && (
            <p className="text-xs text-shell-text-tertiary">No earlier versions.</p>
          )}
        </div>
      )}
    </div>
  );
}

function AnsweredCard({ decision }: { decision: Decision }) {
  const notes = decision.notes || [];
  return (
    <li className="flex flex-col gap-2 rounded-xl border border-shell-border bg-shell-surface p-4">
      <div className="flex flex-wrap items-center gap-2">
        <AgentBadge agent={decision.from_agent} />
        {decision.project_id && (
          <span className="truncate rounded-full bg-shell-bg-deep px-2 py-0.5 text-xs text-shell-text-secondary">
            {decision.project_id}
          </span>
        )}
        <span className="ml-auto text-xs text-shell-text-tertiary">
          {decision.answer?.answered_at
            ? relativeTime(decision.answer.answered_at)
            : decision.withdrawn_at
              ? relativeTime(decision.withdrawn_at)
              : relativeTime(decision.created_at)}
        </span>
      </div>
      <p className="text-sm font-medium text-shell-text">{decision.question}</p>
      {decision.status === "withdrawn" ? (
        <div className="flex items-start gap-2 text-sm">
          <X size={15} className="mt-0.5 shrink-0 text-shell-text-tertiary" aria-hidden="true" />
          <span className="text-shell-text-secondary">
            Withdrawn by {decision.withdrawn_by || decision.from_agent}
            {decision.withdraw_reason ? `: ${decision.withdraw_reason}` : ""}
          </span>
        </div>
      ) : (
        <div className="flex items-center gap-2 text-sm">
          <CheckCircle2 size={15} className="shrink-0 text-accent" />
          <span className="text-shell-text-secondary">
            {decision.status === "superseded" ? "Superseded" : answerLabel(decision)}
          </span>
          {decision.status === "answered" && decision.answer?.source === "mirrored_from_chat" && (
            <span className="text-xs text-shell-text-tertiary">{answerProvenance(decision.answer)}</span>
          )}
        </div>
      )}
      {notes.length > 0 && (
        <div className="flex flex-col gap-1.5 border-l border-shell-border pl-3">
          {notes.map((n) => (
            <div key={n.id} className="flex flex-col gap-0.5 text-xs">
              <span className="text-shell-text-secondary">{n.text}</span>
              <span className="text-shell-text-tertiary">
                {n.author} · {relativeTime(n.created_at)}
              </span>
            </div>
          ))}
        </div>
      )}
      {decision.parent_decision_id && <HistoryTrail decisionId={decision.id} />}
    </li>
  );
}

function AuthRequestCard({
  req,
  onResolved,
}: {
  req: AuthRequest;
  onResolved: () => void;
}) {
  return (
    <li className="flex flex-col gap-2 rounded-xl border border-shell-border bg-shell-bg-deep p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-400">
          <ShieldQuestion size={11} className="shrink-0" />
          Access request
        </span>
        <span className="rounded-full bg-shell-surface px-2 py-0.5 text-xs text-shell-text-secondary">
          {req.framework}
        </span>
      </div>
      <p className="text-sm font-medium text-shell-text break-all">{req.identity_claim}</p>
      {req.reason && (
        <p className="text-xs italic text-shell-text-secondary">"{req.reason}"</p>
      )}
      {req.requested_scopes.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {req.requested_scopes.map((s) => (
            <span
              key={s}
              className="rounded bg-shell-surface px-2 py-0.5 text-[11px] font-mono text-shell-text-secondary"
            >
              {s}
            </span>
          ))}
        </div>
      )}
      <ConsentActions
        requestId={req.id}
        scopes={req.requested_scopes}
        requestedProjectId={req.project_id}
        humanDuration={req.human_duration}
        onResolved={onResolved}
      />
    </li>
  );
}

function ScopeRequestCard({
  req,
  onResolved,
}: {
  req: ScopeRequest;
  onResolved: () => void;
}) {
  // Every requested scope starts ticked; unticking narrows the grant. The
  // backend enforces narrow-not-widen, so only a subset can ever be sent.
  const [granted, setGranted] = useState<string[]>(req.requested_scopes);
  function toggle(scope: string) {
    setGranted((cur) =>
      cur.includes(scope)
        ? cur.filter((s) => s !== scope)
        : req.requested_scopes.filter((s) => s === scope || cur.includes(s)),
    );
  }
  const display = req.agent_display_name?.trim();
  return (
    <li className="flex flex-col gap-2 rounded-xl border border-shell-border bg-shell-bg-deep p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-400">
          <KeyRound size={11} className="shrink-0" />
          Scope request
        </span>
        {/* The agent-supplied project_id is only what was ASKED for. The
            binding that will actually apply is shown by ConsentActions below:
            a global-capable grant lands OS-wide regardless (#3452). */}
        <span className="rounded-full bg-shell-surface px-2 py-0.5 text-xs text-shell-text-secondary">
          {req.project_id ? (
            <>
              Requested project <code>{req.project_id}</code>
            </>
          ) : (
            "No project requested"
          )}
        </span>
        {req.created_ts && (
          <span className="ml-auto inline-flex items-center gap-1 text-xs text-shell-text-tertiary">
            <Clock size={11} className="shrink-0" />
            {relativeTime(req.created_ts)}
          </span>
        )}
      </div>
      <p className="text-sm font-medium text-shell-text break-all">
        {display && display !== req.canonical_id && <span className="mr-1.5">{display}</span>}
        <code className="text-xs text-shell-text-secondary">{req.canonical_id}</code>
      </p>
      {req.reason && (
        <p className="text-xs italic text-shell-text-secondary">"{req.reason}"</p>
      )}
      <fieldset className="flex flex-wrap gap-2">
        <legend className="sr-only">Scopes to grant</legend>
        {req.requested_scopes.map((s) => (
          <label
            key={s}
            className="inline-flex items-center gap-1 rounded bg-shell-surface px-2 py-0.5 text-[11px] font-mono text-shell-text-secondary"
          >
            <input
              type="checkbox"
              checked={granted.includes(s)}
              onChange={() => toggle(s)}
              aria-label={`Grant ${s}`}
            />
            {s}
          </label>
        ))}
      </fieldset>
      <ConsentActions
        requestId={req.id}
        source="agent_scope_requests"
        canonicalId={req.canonical_id}
        scopes={req.requested_scopes}
        grantedScopes={granted}
        requestedProjectId={req.project_id ?? undefined}
        denyReasonRequired
        showEffectiveBinding
        onResolved={onResolved}
      />
    </li>
  );
}

type TabKey = "pending" | "answered" | "withdrawn";

export function DecisionsApp({ windowId: _windowId }: { windowId: string }) {
  const [tab, setTab] = useState<TabKey>("pending");
  const [pending, setPending] = useState<Decision[]>([]);
  const [answered, setAnswered] = useState<Decision[]>([]);
  const [withdrawn, setWithdrawn] = useState<Decision[]>([]);
  const [authRequests, setAuthRequests] = useState<AuthRequest[]>([]);
  const [scopeRequests, setScopeRequests] = useState<ScopeRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const latestSeq = useRef(0);

  const load = useCallback(async (opts?: { silent?: boolean }) => {
    const seq = ++latestSeq.current;
    if (!opts?.silent) setLoading(true);
    // Pending agent scope requests (tsk-6ghcrv) load on their own task, started
    // before the Promise.all below: a 403 (caller owns no agents) or a network
    // error here must not blank the decisions inbox, and a failed decisions
    // load must not stop this list from loading either.
    void (async () => {
      try {
        const sRes = await fetch("/api/agents/scope-requests?status=pending", {
          credentials: "include",
        });
        if (sRes.ok) {
          const data = await sRes.json();
          const reqs = data?.requests;
          if (seq === latestSeq.current)
            setScopeRequests(Array.isArray(reqs) ? (reqs as ScopeRequest[]) : []);
        }
      } catch {
        // Best-effort: keep the last scope-request list in place.
      }
    })();
    try {
      const [pRes, aRes, rRes] = await Promise.all([
        fetch("/api/decisions?status=pending", { credentials: "include" }),
        fetch("/api/decisions?status=answered", { credentials: "include" }),
        fetch("/api/agents/auth-requests?status=pending", { credentials: "include" }),
      ]);
      // Only overwrite a list when its request actually succeeded; a transient
      // failure must not blank out decisions the user can still act on.
      // The seq re-check must sit AFTER each awaited json() parse — a newer
      // load can start while a body is still streaming, and a check placed
      // before the await would let the stale body land anyway.
      if (pRes.ok) {
        const next = asDecisionList(await pRes.json());
        if (seq === latestSeq.current) setPending(next);
      }
      if (aRes.ok) {
        const next = asDecisionList(await aRes.json());
        if (seq === latestSeq.current) setAnswered(next);
      }
      if (rRes.ok) {
        const data = await rRes.json();
        const reqs = (data?.requests ?? data ?? []) as AuthRequest[];
        if (seq === latestSeq.current) setAuthRequests(Array.isArray(reqs) ? reqs : []);
      }
      // Withdrawn decisions (tsk-5dulr5) load on their own, outside the
      // Promise.all above, so a failure here never blanks the pending inbox.
      try {
        const wRes = await fetch("/api/decisions?status=withdrawn", { credentials: "include" });
        if (wRes.ok) {
          const next = asDecisionList(await wRes.json());
          if (seq === latestSeq.current) setWithdrawn(next);
        }
      } catch {
        // Best-effort: keep the last withdrawn list in place.
      }
    } catch {
      // Network error: keep whatever was last loaded in place.
    } finally {
      // Deliberately NOT seq-guarded: loading tracks this non-silent call's
      // own lifecycle. Only the mount load is non-silent; if a silent focus
      // refresh outraces it, a guarded clear would leave "Loading..." stuck
      // forever with data already on screen.
      if (!opts?.silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // Silent: a background refresh must not swap the decisions the user is
  // reading for the loading placeholder.
  const refreshSilently = useCallback(() => load({ silent: true }), [load]);
  useRefreshOnFocus(refreshSilently);

  const { stale } = useOsEvents(["decision.answered", "decision.note", "decision.withdrawn"], () => {
    void refreshSilently();
  });

  const answer = useCallback(
    async (id: string, value: string | string[], otherValue?: string, note?: string) => {
      const body: Record<string, unknown> = { value };
      if (otherValue !== undefined) body.other_value = otherValue;
      if (note !== undefined) body.note = note;
      const res = await fetch(`/api/decisions/${id}/answer`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        const detail = data?.detail;
        throw new Error(
          typeof detail === "string" ? detail : "Could not record answer.",
        );
      }
      await load({ silent: true });
    },
    [load],
  );

  const addNote = useCallback(
    async (id: string, text: string) => {
      const res = await fetch(`/api/decisions/${id}/note`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        const detail = data?.detail;
        throw new Error(
          typeof detail === "string" ? detail : "Could not add note.",
        );
      }
      await load({ silent: true });
    },
    [load],
  );

  const list = tab === "pending" ? pending : tab === "answered" ? answered : withdrawn;

  return (
    <div className="flex h-full flex-col overflow-hidden bg-shell-bg">
      {/* Header */}
      <div className="flex items-center gap-2 border-b border-shell-border px-5 py-4">
        <Inbox size={18} className="text-accent" />
        <h1 className="text-base font-semibold text-shell-text">Decisions</h1>
        {stale && (
          <span className="text-[11px] text-shell-text-tertiary" aria-label="live updates paused">paused</span>
        )}
        {pending.length > 0 && (
          <span className="ml-1 inline-flex h-5 min-w-[20px] items-center justify-center rounded-full bg-accent px-1.5 text-xs font-semibold text-shell-bg">
            {pending.length}
          </span>
        )}
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-1 border-b border-shell-border px-5 py-2.5">
        {(["pending", "answered", "withdrawn"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            aria-pressed={tab === t}
            className={[
              "rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
              tab === t
                ? "bg-shell-surface text-shell-text shadow-sm"
                : "text-shell-text-secondary hover:text-shell-text",
            ].join(" ")}
          >
            {t === "pending"
              ? `Pending${pending.length ? ` (${pending.length})` : ""}`
              : t === "answered"
                ? "Archive"
                : "Withdrawn"}
          </button>
        ))}
      </div>

      {/* Body */}
      <div className="flex-1 overflow-y-auto px-5 py-4">
        {/* Pending external-agent access requests — an audit/manager surface
            mirroring the bell + toast consent actions. Shown on the pending tab. */}
        {tab === "pending" && authRequests.length > 0 && (
          <section className="mb-4 flex flex-col gap-2" aria-label="Access requests">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-shell-text-tertiary">
              <ShieldQuestion size={13} className="shrink-0 text-amber-400" />
              Access requests ({authRequests.length})
            </h2>
            <ul className="flex flex-col gap-2">
              {authRequests.map((req) => (
                <AuthRequestCard
                  key={req.id}
                  req={req}
                  onResolved={() => load({ silent: true })}
                />
              ))}
            </ul>
          </section>
        )}
        {/* Pending agent scope requests (tsk-6ghcrv): an existing agent asking
            for more scopes on its own identity. Approve can grant a subset;
            deny requires a reason. */}
        {tab === "pending" && scopeRequests.length > 0 && (
          <section className="mb-4 flex flex-col gap-2" aria-label="Scope requests">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-shell-text-tertiary">
              <KeyRound size={13} className="shrink-0 text-amber-400" />
              Scope requests ({scopeRequests.length})
            </h2>
            <ul className="flex flex-col gap-2">
              {scopeRequests.map((req) => (
                <ScopeRequestCard
                  key={req.id}
                  req={req}
                  onResolved={() => load({ silent: true })}
                />
              ))}
            </ul>
          </section>
        )}
        {loading ? (
          <p className="text-sm text-shell-text-tertiary">Loading...</p>
        ) : list.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-16 text-center">
            <Inbox size={28} className="text-shell-text-tertiary" />
            <p className="text-sm text-shell-text-secondary">
              {tab === "pending"
                ? "No decisions waiting on you."
                : tab === "answered"
                  ? "No answered decisions yet."
                  : "No withdrawn decisions."}
            </p>
          </div>
        ) : (
          <ul className="flex flex-col gap-3">
            {list.map((d) =>
              tab === "pending" ? (
                <DecisionCard key={d.id} decision={d} onAnswer={answer} onAddNote={addNote} />
              ) : (
                <AnsweredCard key={d.id} decision={d} />
              ),
            )}
          </ul>
        )}
      </div>
    </div>
  );
}
