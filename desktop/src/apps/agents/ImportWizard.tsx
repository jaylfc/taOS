import { useState, useEffect } from "react";
import { Upload, ChevronLeft } from "lucide-react";
import { PillButton } from "@/components/look";
import { WizardFrame } from "./WizardFrame";
import { isValidSlug } from "@/lib/slug";
import { validateBundleFile, buildImportFormData, type SecretRow } from "./importBundle";
import { FrameworkStep } from "./import/FrameworkStep";
import { BundleStep } from "./import/BundleStep";
import { DetailsStep } from "./import/DetailsStep";
import { ReviewStep } from "./import/ReviewStep";

export function ImportWizard({
  open,
  onClose,
}: {
  open: boolean;
  onClose: (imported?: boolean) => void;
}) {
  const [step, setStep] = useState(0);

  // Step 1: Bundle file
  const [bundle, setBundle] = useState<File | null>(null);

  // Step 2: Details
  const [name, setName] = useState("");
  const [customSlug, setCustomSlug] = useState<string | null>(null);
  const [editingSlug, setEditingSlug] = useState(false);
  const [model, setModel] = useState("");
  const [secrets, setSecrets] = useState<SecretRow[]>([]);

  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);

  // Reset when opened
  useEffect(() => {
    if (open) {
      setStep(0);
      setBundle(null);
      setName("");
      setCustomSlug(null);
      setEditingSlug(false);
      setModel("");
      setSecrets([]);
      setImporting(false);
      setImportError(null);
    }
  }, [open]);

  if (!open) return null;

  const STEPS = ["Framework", "Bundle", "Details", "Review"];
  const totalSteps = STEPS.length;
  const reviewStep = totalSteps - 1;

  const bundleCheck = validateBundleFile(bundle);

  const canNext = () => {
    if (step === 0) return true; // Hermes locked in
    if (step === 1) return bundleCheck.ok;
    if (step === 2) {
      if (name.trim().length === 0) return false;
      if (customSlug !== null && !isValidSlug(customSlug)) return false;
      return true;
    }
    return true;
  };


  async function handleImport() {
    const check = validateBundleFile(bundle);
    if (!check.ok || !bundle) {
      setImportError(check.error ?? "Select a valid bundle.");
      return;
    }
    setImporting(true);
    setImportError(null);
    try {
      const fd = buildImportFormData({
        framework: "hermes",
        bundle,
        name: customSlug || name.trim(),
        model,
        secrets,
      });
      const res = await fetch("/api/agents/import", {
        method: "POST",
        credentials: "include",
        body: fd,
      });
      if (!res.ok) {
        let msg = `Import failed (${res.status})`;
        try {
          const err = await res.json();
          if (err?.error) msg = String(err.error);
        } catch { /* non-JSON error body: keep status message */ }
        setImportError(msg);
        setImporting(false);
        return;
      }
      onClose(true);
    } catch (e) {
      setImportError(e instanceof Error ? e.message : "Network error");
      setImporting(false);
    }
  }

  return (
    <WizardFrame
      title="Import Agent"
      steps={STEPS}
      step={step}
      busy={importing}
      onClose={() => onClose()}
      error={importError}
      onDismissError={() => setImportError(null)}
      actions={
        <>
          <PillButton icon={ChevronLeft} disabled={importing} onClick={() => (step === 0 ? onClose() : setStep(step - 1))}>
            {step === 0 ? "Cancel" : "Back"}
          </PillButton>
          {step < reviewStep ? (
            <PillButton variant="primary" onClick={() => setStep(step + 1)} disabled={!canNext()}>
              Next
            </PillButton>
          ) : (
            <PillButton variant="primary" icon={Upload} onClick={handleImport} disabled={importing}>
              {importing ? "Importing..." : "Import Agent"}
            </PillButton>
          )}
        </>
      }
    >
          {/* Step 0: Framework (Hermes locked) */}
          {step === 0 && <FrameworkStep />}
          {step === 1 && <BundleStep bundle={bundle} setBundle={setBundle} />}
          {step === 2 && (
            <DetailsStep
              name={name} setName={setName} customSlug={customSlug} setCustomSlug={setCustomSlug}
              editingSlug={editingSlug} setEditingSlug={setEditingSlug} model={model} setModel={setModel}
              secrets={secrets} setSecrets={setSecrets}
            />
          )}
          {step === 3 && <ReviewStep bundle={bundle} name={name} customSlug={customSlug} model={model} secrets={secrets} />}
    </WizardFrame>
  );
}
