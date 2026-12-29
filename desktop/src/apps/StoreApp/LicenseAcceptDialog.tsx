import { useCallback } from "react";
import { PillButton } from "@/components/look";
import { StoreDialog } from "./StoreDialog";

interface Props {
  appName: string;
  weightsLicense: string;
  text: string;
  submitting?: boolean;
  error?: string | null;
  /** Re-POSTs the install with accepted: true. */
  onAccept: () => void;
  onDecline: () => void;
}

/**
 * Single-accept license dialog shown before installing a service whose
 * backend pins non-commercial model weights (#169) -- e.g. musicgen's
* MIT wrapper around Meta's CC-BY-NC 4.0 weights. Asks a
 * single "I agree" question about a weights license instead of a
 * multi-capability grant.
 */
export function LicenseAcceptDialog({
  appName,
  weightsLicense,
  text,
  submitting = false,
  error = null,
  onAccept,
  onDecline,
}: Props) {
  const handleAccept = useCallback(() => {
    if (!submitting) onAccept();
  }, [submitting, onAccept]);

  return (
    <StoreDialog
      label={`${appName} weights license`}
      title={`${appName} has licence terms to accept`}
      submitting={submitting}
      error={error}
      onDismiss={onDecline}
      actions={
        <>
          <PillButton onClick={onDecline} disabled={submitting} className="h-11">Cancel</PillButton>
          <PillButton variant="primary" onClick={handleAccept} disabled={submitting} className="h-11">
            {submitting ? "Installing…" : "Agree & Install"}
          </PillButton>
        </>
      }
    >
      <p className="m-0 text-sm leading-relaxed text-shell-text [overflow-wrap:anywhere]">{text}</p>
      <p className="m-0 text-xs text-shell-text/70">
        Licence: <span className="font-semibold text-shell-text">{weightsLicense || "see the text above"}</span>
      </p>
    </StoreDialog>
  );
}

export default LicenseAcceptDialog;
