import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { CircleAlert, CircleCheck, RotateCcw } from "lucide-react";
import { PillButton } from "@/components/look";
import { getFocusableElements, useFocusTrap } from "@/hooks/use-focus-trap";
import { MUTED } from "./activity/parts";

// #1743: a recovery action in the Activity tab. On edge devices a local model
// can stall (endless NPU generation, unresponsive inference) while the
// controller stays up, and recovery previously meant SSH + `systemctl restart
// rkllama qmd`. This restarts those backend services from the UI, with a
// confirmation first since it interrupts any running inference.

interface UnitResult { unit: string; ok?: boolean; scope?: string; detail?: string }

interface RestartResponse {
  status: string;
  restarted: string[];
  failed: UnitResult[];
  results: UnitResult[];
  detail?: string;
}

type Phase = "idle" | "confirm" | "running" | "done" | "error";

const unitLabel = (unit: string) => unit.replace(/\.service$/, "");

function doneTitle(r: RestartResponse): string {
  if (r.status === "noop") return "Nothing to restart";
  if (r.failed.length === 0) return "AI services restarted";
  return r.restarted.length > 0 ? "Some AI services restarted" : "Could not restart AI services";
}

export function AiStackRecovery({ onRecovered, trigger, hidden = false }: {
  onRecovered?: () => void;
  /** Another way to ask, for a menu. Without one a button is drawn. */
  trigger?: (ask: () => void) => ReactNode;
  /** The window is minimised. The dialog sits on the page, outside the window,
   *  so it has to be told: it goes away and comes back as it was. */
  hidden?: boolean;
}) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [result, setResult] = useState<RestartResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const asker = useRef<HTMLDivElement>(null);
  const shown = phase !== "idle" && !hidden;
  // back to the button that is there now: a new layout replaces the old one
  useFocusTrap(panel, shown, () => getFocusableElements(asker.current)[0] ?? null);
  // each step replaces the buttons: keep the focus inside the dialog
  useEffect(() => {
    if (!shown) return;
    (panel.current?.querySelector<HTMLElement>("button") ?? panel.current)?.focus();
  }, [phase, shown]);

  const run = async () => {
    setPhase("running");
    setError(null);
    try {
      const r = await fetch("/api/system/ai-stack/restart", { method: "POST" });
      const body = await r.json().catch(() => null);
      if (r.status === 403) {
        setError("Admin access is required to restart AI services.");
        setPhase("error");
        return;
      }
      if (!r.ok || !body) {
        setError((body && body.error) || "The restart request failed.");
        setPhase("error");
        return;
      }
      setResult(body as RestartResponse);
      setPhase("done");
      onRecovered?.();
    } catch (e) {
      setError((e as Error).message || "Network error");
      setPhase("error");
    }
  };

  const close = () => {
    setPhase("idle");
    setResult(null);
    setError(null);
  };

  const ask = () => setPhase("confirm");
  const title = "m-0 flex items-center gap-2 text-base font-semibold";

  return (
    <>
      <div ref={asker} className="contents">
        {trigger ? trigger(ask) : (
          <PillButton icon={RotateCcw} onClick={ask}>Restart AI services</PillButton>
        )}
      </div>

      {shown && createPortal(
        <div
          className="fixed inset-0 z-[10002] flex items-center justify-center bg-shell-scrim p-4"
          onKeyDown={(e) => {
            if (e.key === "Escape" && phase !== "running") {
              e.stopPropagation();
              close();
            }
          }}
        >
          <div
            ref={panel}
            role="dialog"
            aria-modal="true"
            aria-label="Restart AI services"
            tabIndex={-1}
            className="flex max-h-full w-full max-w-md flex-col gap-4 overflow-y-auto rounded-3xl border border-shell-border bg-shell-bg p-5 text-shell-text shadow-2xl outline-none"
          >
            {phase === "confirm" && (
              <>
                <h2 className={title}>Restart AI services?</h2>
                <p className={`m-0 text-sm ${MUTED}`}>
                  This restarts the managed AI backend services installed on the controller, such as rkllama and
                  qmd, and interrupts any running generation. The desktop and your agents stay up.
                </p>
                <div className="flex justify-end gap-2">
                  <PillButton onClick={close}>Cancel</PillButton>
                  <PillButton variant="primary" onClick={run}>Restart</PillButton>
                </div>
              </>
            )}

            {phase === "running" && (
              <p role="status" className={`m-0 text-sm ${MUTED}`}>Restarting AI services…</p>
            )}

            {phase === "done" && result && (
              <>
                <h2 className={title}>
                  {result.failed.length === 0
                    ? <CircleCheck size={18} className="text-(--color-shell-hue-green)" aria-hidden="true" />
                    : <CircleAlert size={18} className="text-(--color-shell-hue-yellow)" aria-hidden="true" />}
                  {doneTitle(result)}
                </h2>
                {result.status === "noop" && (
                  <p className={`m-0 text-sm ${MUTED}`}>{result.detail ?? "No managed AI backends are installed on the controller."}</p>
                )}
                {result.results.length > 0 && (
                  <ul className="m-0 list-none space-y-1.5 p-0 text-sm" aria-label="Restart results">
                    {result.results.map((r) => (
                      <li key={r.unit} className="flex items-start justify-between gap-3">
                        <span className={MUTED}>{unitLabel(r.unit)}</span>
                        <span className={`text-right [overflow-wrap:anywhere] ${r.ok ? "text-(--color-shell-hue-green)" : "text-(--color-shell-hue-yellow)"}`}>
                          {r.ok ? "restarted" : r.detail ?? "failed"}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
                {result.failed.length > 0 && (
                  <p className={`m-0 text-xs ${MUTED}`}>
                    Some services could not be restarted automatically. They may need permissions
                    this device has not granted yet.
                  </p>
                )}
                <div className="flex justify-end"><PillButton onClick={close}>Close</PillButton></div>
              </>
            )}

            {phase === "error" && (
              <>
                <h2 className={title}>
                  <CircleAlert size={18} className="text-shell-danger" aria-hidden="true" />
                  Restart failed
                </h2>
                <p role="alert" className={`m-0 text-sm ${MUTED}`}>{error}</p>
                <div className="flex justify-end"><PillButton onClick={close}>Close</PillButton></div>
              </>
            )}
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}
