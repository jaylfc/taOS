import { useEffect, useRef, useState } from "react";
import { History } from "lucide-react";
import type { Decision } from "./types";
import { answerLabel, asDecisionList, relativeTime } from "./format";

export function DecisionHistory({ decisionId }: { decisionId: string }) {
  const [open, setOpen] = useState(false);
  const [chain, setChain] = useState<Decision[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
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
      if (alive.current) setChain(items);
    } catch (e) {
      if (alive.current) setError(e instanceof Error ? e.message : "Could not load history.");
    } finally {
      if (alive.current) setLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <button type="button" onClick={() => void toggle()} aria-expanded={open} className="inline-flex min-h-11 items-center gap-2 self-start text-sm font-medium text-shell-text/70 hover:text-shell-text">
        <History size={14} aria-hidden="true" />
        {open ? "Hide history" : "View history"}
      </button>
      {open && (
        <div className="flex flex-col gap-2 border-l border-shell-border pl-3">
          {loading && <p className="m-0 text-sm text-shell-text/70">Loading history...</p>}
          {error && <p className="m-0 text-sm text-shell-danger" role="alert">{error}</p>}
          {chain && chain.length > 0 && (
            <ol className="m-0 flex list-none flex-col gap-2 p-0" data-testid="decision-history">
              {chain.map((d, i) => (
                <li key={d.id} className="flex flex-col gap-0.5 text-sm">
                  <span className="text-shell-text/70"><span className="mr-1.5 text-shell-text/50">{i + 1}.</span>{d.question}</span>
                  <span className="pl-4 text-xs text-shell-text/70">
                    {d.status === "superseded" ? "superseded" : d.status === "withdrawn" ? "withdrawn" : answerLabel(d)} · {relativeTime(d.answer?.answered_at ?? d.created_at)}
                  </span>
                </li>
              ))}
            </ol>
          )}
          {chain && chain.length === 0 && !loading && <p className="m-0 text-sm text-shell-text/70">No earlier versions.</p>}
        </div>
      )}
    </div>
  );
}
