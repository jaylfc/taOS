import { Play, X, ChevronRight, ChevronLeft, Check } from "lucide-react";
import { Button, Card } from "@/components/ui";
import { PersonaPicker } from "@/components/persona-picker/PersonaPicker";
import { useDeployWizard, STEPS } from "./deploy/use-deploy-wizard";
import { NameStep } from "./deploy/NameStep";
import { FrameworkStep } from "./deploy/FrameworkStep";
import { ModelStep } from "./deploy/ModelStep";
import { MemoryModeStep } from "./deploy/MemoryModeStep";
import { PermissionsStep } from "./deploy/PermissionsStep";
import { FailureStep } from "./deploy/FailureStep";
import { ReviewStep } from "./deploy/ReviewStep";

export { MemoryWizardStep, type MemoryWizardStepProps } from "./deploy/MemoryWizardStep";

/* ------------------------------------------------------------------ */
/*  DeployWizard                                                       */
/* ------------------------------------------------------------------ */
export function DeployWizard({
  open,
  onClose,
}: {
  open: boolean;
  onClose: (deployed?: boolean) => void;
}) {
  const w = useDeployWizard(open, onClose);
  const { step, setStep, setPersona, selectedModel, deployError, deploying, canNext, handleDeploy, reviewStep } = w;

  if (!open) return null;

  return (
    <div
      className="absolute inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      style={{
        paddingTop: "calc(1rem + env(safe-area-inset-top, 0px))",
        paddingBottom: "calc(1rem + env(safe-area-inset-bottom, 0px))",
      }}
      onClick={() => onClose()}
      role="dialog"
      aria-modal="true"
      aria-label="Deploy Agent"
    >
      <div
        className="w-full max-w-lg max-h-full min-h-0 bg-shell-surface rounded-xl border border-white/10 shadow-2xl overflow-hidden flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-white/5 shrink-0">
          <div className="flex items-center gap-2">
            <Play size={16} className="text-accent" />
            <h2 className="text-sm font-semibold">Deploy Agent</h2>
          </div>
          <Button
            variant="ghost"
            size="icon"
            className="h-7 w-7"
            onClick={() => onClose()}
            aria-label="Close wizard"
          >
            <X size={16} />
          </Button>
        </div>

        {/* Step indicators */}
        <div className="flex items-center gap-1 px-5 py-3 border-b border-white/5 shrink-0 overflow-x-auto">
          {STEPS.map((label, i) => (
            <div key={label} className="flex items-center gap-1">
              <div
                title={label}
                aria-label={label}
                aria-current={i === step ? "step" : undefined}
                className={`w-6 h-6 rounded-full flex items-center justify-center text-[10px] font-medium transition-colors ${
                  i < step
                    ? "bg-accent/20 text-accent"
                    : i === step
                      ? "bg-accent text-white"
                      : "bg-white/5 text-shell-text-tertiary"
                }`}
              >
                {i < step ? <Check size={12} /> : i + 1}
              </div>
              {/* Only the active step shows its label, so the rail never
                  wraps. Completed/upcoming steps are compact numbered dots. */}
              {i === step && (
                <span className="text-[11px] font-medium text-shell-text whitespace-nowrap ml-0.5">
                  {label}
                </span>
              )}
              {i < STEPS.length - 1 && (
                <div className={`w-4 h-px mx-1 ${i < step ? "bg-accent/30" : "bg-white/10"}`} />
              )}
            </div>
          ))}
        </div>

        {/* Body */}
        <div className="px-5 py-5 flex-1 min-h-0 overflow-y-auto">
          {/* Step 0: Persona */}
          {step === 0 && (
            <Card className="p-0 border-0 bg-transparent shadow-none">
              <PersonaPicker
                onSelect={(s) => {
                  setPersona(s);
                  setStep(1);
                }}
              />
            </Card>
          )}

          {step === 1 && <NameStep w={w} />}
          {step === 2 && <FrameworkStep w={w} />}
          {step === 3 && <ModelStep w={w} />}
          {step === 4 && <MemoryModeStep w={w} />}
          {step === 5 && <PermissionsStep w={w} />}
          {step === 6 && <FailureStep w={w} />}
          {step === 7 && <ReviewStep w={w} />}
        </div>

        {/* Error */}
        {deployError && (
          <div
            role="alert"
            className="mx-5 mb-3 px-3 py-2 rounded-lg bg-red-500/15 border border-red-500/30 text-xs text-red-300"
          >
            {deployError}
          </div>
        )}

        {/* Footer — hidden while the inline model picker is active (has its own nav) */}
        {!(step === 3 && !selectedModel) && (
        <div className="flex items-center justify-between px-5 py-3 border-t border-white/5 shrink-0">
          <Button
            variant="outline"
            size="sm"
            onClick={() => (step === 0 ? onClose() : setStep(step - 1))}
          >
            <ChevronLeft size={14} />
            {step === 0 ? "Cancel" : "Back"}
          </Button>

          {step < reviewStep ? (
            <Button
              size="sm"
              onClick={() => setStep(step + 1)}
              disabled={!canNext()}
            >
              Next
              <ChevronRight size={14} />
            </Button>
          ) : (
            <Button
              size="sm"
              onClick={handleDeploy}
              disabled={deploying}
              className="bg-emerald-600 hover:bg-emerald-500 text-white"
            >
              <Play size={13} />
              {deploying ? "Deploying..." : "Deploy Agent"}
            </Button>
          )}
        </div>
        )}
      </div>
    </div>
  );
}
