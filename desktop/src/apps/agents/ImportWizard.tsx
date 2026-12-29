import { useState, useEffect } from "react";
import { Upload, X, ChevronRight, ChevronLeft, Check } from "lucide-react";
import { Button } from "@/components/ui";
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
    <div
      className="absolute inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      style={{
        paddingTop: "calc(1rem + env(safe-area-inset-top, 0px))",
        paddingBottom: "calc(1rem + env(safe-area-inset-bottom, 0px))",
      }}
      onClick={() => onClose()}
      role="dialog"
      aria-modal="true"
      aria-label="Import Agent"
    >
      <div
        className="w-full max-w-lg max-h-full min-h-0 bg-shell-surface rounded-xl border border-white/10 shadow-2xl overflow-hidden flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-white/5 shrink-0">
          <div className="flex items-center gap-2">
            <Upload size={16} className="text-accent" />
            <h2 className="text-sm font-semibold">Import Agent</h2>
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
              <span
                className={`text-[11px] hidden sm:inline ${
                  i === step ? "text-shell-text" : "text-shell-text-tertiary"
                }`}
              >
                {label}
              </span>
              {i < STEPS.length - 1 && <div className="w-4 h-px bg-white/10 mx-0.5" />}
            </div>
          ))}
        </div>

        {/* Body */}
        <div className="px-5 py-5 flex-1 min-h-0 overflow-y-auto">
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
        </div>

        {/* Error */}
        {importError && (
          <div className="mx-5 mb-3 px-3 py-2 rounded-lg bg-red-500/15 border border-red-500/30 text-xs text-red-300 flex items-start justify-between gap-2">
            <span role="alert" className="min-w-0">{importError}</span>
            <button
              type="button"
              onClick={() => setImportError(null)}
              className="text-red-300/70 hover:text-red-200 shrink-0"
              aria-label="Dismiss error"
            >
              <X size={13} />
            </button>
          </div>
        )}

        {/* Footer */}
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
            <Button size="sm" onClick={() => setStep(step + 1)} disabled={!canNext()}>
              Next
              <ChevronRight size={14} />
            </Button>
          ) : (
            <Button
              size="sm"
              onClick={handleImport}
              disabled={importing}
              className="bg-emerald-600 hover:bg-emerald-500 text-white"
            >
              <Upload size={13} />
              {importing ? "Importing..." : "Import Agent"}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
