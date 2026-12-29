import { Play, ChevronLeft } from "lucide-react";
import { Card } from "@/components/ui";
import { PillButton } from "@/components/look";
import { WizardFrame } from "./WizardFrame";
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

  // A picker over the wizard closes first; the wizard keeps what was typed.
  const close = () => {
    if (w.fallbackModelOpen) w.setFallbackModelOpen(false);
    else onClose();
  };
  // The inline model picker has its own way on while nothing is chosen.
  const picking = step === 3 && !selectedModel;

  return (
    <WizardFrame
      title="Deploy Agent"
      steps={STEPS}
      step={step}
      busy={deploying}
      onClose={close}
      error={deployError}
      actions={
        !picking && (
          <>
            <PillButton icon={ChevronLeft} disabled={deploying} onClick={() => (step === 0 ? onClose() : setStep(step - 1))}>
              {step === 0 ? "Cancel" : "Back"}
            </PillButton>
            {step < reviewStep ? (
              <PillButton variant="primary" onClick={() => setStep(step + 1)} disabled={!canNext()}>
                Next
              </PillButton>
            ) : (
              <PillButton variant="primary" icon={Play} onClick={handleDeploy} disabled={deploying}>
                {deploying ? "Deploying..." : "Deploy Agent"}
              </PillButton>
            )}
          </>
        )
      }
    >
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
    </WizardFrame>
  );
}
