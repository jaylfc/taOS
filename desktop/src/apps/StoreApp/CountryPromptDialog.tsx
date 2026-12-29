import { useState } from "react";
import { CountrySelect } from "@/components/CountrySelect";
import { PillButton } from "@/components/look";
import { StoreDialog } from "./StoreDialog";

interface Props {
  appName: string;
  detail: string;
  submitting?: boolean;
  error?: string | null;
  /** Re-POSTs the install with the chosen country; the server saves it to the person's profile. */
  onSave: (code: string) => void;
  onDecline: () => void;
}

/**
 * Asked when a territory-limited licence needs the person's country and it is
 * not set yet. The same value can be set any time in Settings, Account.
 */
export function CountryPromptDialog({ appName, detail, submitting = false, error = null, onSave, onDecline }: Props) {
  const [code, setCode] = useState("");

  return (
    <StoreDialog
      label={`${appName} country`}
      title="Which country are you in?"
      submitting={submitting}
      error={error}
      onDismiss={onDecline}
      actions={
        <>
          <PillButton onClick={onDecline} disabled={submitting} className="h-11">Cancel</PillButton>
          <PillButton variant="primary" onClick={() => { if (code && !submitting) onSave(code); }} disabled={!code || submitting} className="h-11">
            {submitting ? "Saving..." : "Save and continue"}
          </PillButton>
        </>
      }
    >
      <p className="m-0 text-sm leading-relaxed text-shell-text">{detail}</p>
      <CountrySelect value={code} onChange={setCode} disabled={submitting} aria-label="Your country" />
      <p className="m-0 text-xs text-shell-text/70">Saved to your account. You can change it in Settings, Account.</p>
    </StoreDialog>
  );
}

export default CountryPromptDialog;
