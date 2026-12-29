import { type ReactNode } from "react";
import { Check, X } from "lucide-react";
import { Dialog, RoundButton } from "@/components/look";
import { DANGER_TEXT, QUIET_TEXT } from "./look";

/** The shape of a many-step dialog: where you are, the step, the way on. */
export function WizardFrame({
  title,
  steps,
  step,
  busy,
  onClose,
  error,
  onDismissError,
  actions,
  children,
}: {
  title: string;
  steps: readonly string[];
  step: number;
  /** The work is running: nothing closes it, so a refusal is seen. */
  busy: boolean;
  onClose: () => void;
  error: string | null;
  onDismissError?: () => void;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Dialog title={title} onClose={onClose} busy={busy} actions={actions} className="w-[34rem] max-md:[&_button:not([role=switch])]:min-h-11 max-md:[&_select]:min-h-11">
      <div className="flex shrink-0 items-center gap-3">
        <ol aria-label="Steps" className="m-0 flex min-w-0 flex-1 list-none items-center gap-1.5 p-0">
          {steps.map((label, i) => (
            <li
              key={label}
              title={label}
              aria-label={label}
              aria-current={i === step ? "step" : undefined}
              className={`h-1.5 min-w-0 flex-1 rounded-full ${i <= step ? "bg-accent" : "bg-shell-surface-active"}`}
            >
              {i < step && <Check className="sr-only" aria-hidden="true" />}
            </li>
          ))}
        </ol>
        <RoundButton icon={X} label="Close wizard" onClick={onClose} disabled={busy} />
      </div>
      <p className={`m-0 shrink-0 text-xs font-semibold ${QUIET_TEXT}`}>
        Step {step + 1} of {steps.length}: {steps[step]}
      </p>
      <div className="min-h-[22rem]">{children}</div>
      {error && (
        <div className="flex shrink-0 items-start justify-between gap-2">
          <p role="alert" className={`m-0 min-w-0 text-sm [overflow-wrap:anywhere] ${DANGER_TEXT}`}>{error}</p>
          {onDismissError && <RoundButton icon={X} label="Dismiss error" onClick={onDismissError} />}
        </div>
      )}
    </Dialog>
  );
}
