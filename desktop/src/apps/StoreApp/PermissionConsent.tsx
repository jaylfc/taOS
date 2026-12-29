import { useCallback, useState } from "react";
import { PillButton } from "@/components/look";
import { StoreDialog } from "./StoreDialog";
import { grantUserspacePermissions } from "@/lib/userspace-apps";

/**
 * Capabilities that require explicit user consent before an app can use
 * them. Mirrors tinyagentos/userspace/capabilities.py GATED_CAPS exactly --
 * keep in sync if the backend vocabulary changes.
 */
export const GATED_CAPS = new Set(["app.net", "app.agent", "app.llm", "app.memory"]);

/**
 * One-line, human descriptions per capability, for the consent dialog.
 * Mirrors tinyagentos/userspace/capabilities.py CAPABILITY_DESCRIPTIONS.
 */
const CAPABILITY_DESCRIPTIONS: Record<string, string> = {
  "app.kv": "Store and read its own app data",
  "app.table": "Store and read its own structured data",
  "app.files": "Read and write files in its own app folder",
  "app.notify": "Send you notifications",
  "app.window": "Open and manage its own windows",
  "app.net": "Connect to the internet",
  "app.agent": "Ask your taOS Agent for help",
  "app.llm": "Use a language model",
  "app.memory": "Read and write your memories",
};

/** A human one-liner for a capability. Mirrors describe_capability() in
 * capabilities.py: a `network:<origin>` grant renders as "Connect to
 * <origin>"; anything unrecognised falls back to the raw token. */
function describeCapability(cap: string): string {
  if (cap.startsWith("network:")) return `Connect to ${cap.slice("network:".length)}`;
  return CAPABILITY_DESCRIPTIONS[cap] ?? cap;
}

interface Props {
  appId: string;
  appName: string;
  /** The permissions this dialog is asking about (typically new_permissions
   * from the install response). */
  requested: string[];
  /** Permissions already granted before this consent, preserved on Allow so
   * a re-consent (update) never revokes an earlier grant. */
  alreadyGranted?: string[];
  /** Called after the granted permissions have been POSTed. */
  onAllow: (granted: string[]) => void;
  /** Called when the user denies or dismisses the dialog; no new permission
   * is granted. */
  onDeny: () => void;
}

export function PermissionConsent({
  appId,
  appName,
  requested,
  alreadyGranted = [],
  onAllow,
  onDeny,
}: Props) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleAllow = useCallback(async () => {
    setSubmitting(true);
    setError(null);
    try {
      const granted = Array.from(new Set([...alreadyGranted, ...requested]));
      await grantUserspacePermissions(appId, granted);
      onAllow(granted);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
      setSubmitting(false);
    }
  }, [appId, alreadyGranted, requested, onAllow]);

  return (
    <StoreDialog
      label={`Permissions for ${appName}`}
      title={`${appName} wants permission to:`}
      submitting={submitting}
      error={error}
      onDismiss={onDeny}
      actions={
        <>
          <PillButton onClick={onDeny} disabled={submitting} className="h-11">Deny</PillButton>
          <PillButton variant="primary" onClick={handleAllow} disabled={submitting} className="h-11">
            {submitting ? "Allowing…" : "Allow"}
          </PillButton>
        </>
      }
    >
      <ul className="m-0 list-none divide-y divide-shell-border rounded-[20px] bg-shell-surface px-[18px]">
        {requested.map((cap) => {
          const sensitive = GATED_CAPS.has(cap);
          return (
            <li key={cap} className="flex items-start gap-2 py-2.5 text-[13px]">
              {sensitive && <span aria-hidden className="leading-tight text-shell-hue-orange">⚠</span>}
              <span className={sensitive ? "font-semibold leading-tight text-shell-text" : "leading-tight text-shell-text/70"}>
                {describeCapability(cap)}
              </span>
            </li>
          );
        })}
      </ul>
    </StoreDialog>
  );
}

export default PermissionConsent;
