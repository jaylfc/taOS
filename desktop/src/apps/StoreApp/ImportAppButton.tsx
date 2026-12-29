import { useCallback, useRef, useState } from "react";
import { Upload } from "lucide-react";
import { PillButton } from "@/components/look";
import {
  installUserspaceApp,
  fetchUserspaceAppRow,
  USERSPACE_APPS_CHANGED,
  type InstallResult,
} from "@/lib/userspace-apps";
import { emitAppEvent } from "@/lib/app-event-bus";
import { PermissionConsent } from "./PermissionConsent";

/** Import a .taosapp package from disk and install it as a userspace app.
 * When the install requests new permissions, the consent dialog shows before
 * anything sensitive is granted -- the app itself is already installed at
 * that point (with only its free capabilities usable) so it can never be
 * blocked on a decision the user hasn't made yet. */
export function ImportAppButton() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [consent, setConsent] = useState<{
    appId: string;
    appName: string;
    requested: string[];
    alreadyGranted: string[];
  } | null>(null);

  const handleFile = useCallback(async (file: File) => {
    setBusy(true);
    setError(null);
    try {
      const result: InstallResult = await installUserspaceApp(file);
      // The row is now enabled and visible regardless of consent -- only its
      // gated capabilities are withheld until the user answers below.
      emitAppEvent(USERSPACE_APPS_CHANGED);
      if (result.needs_consent) {
        const row = await fetchUserspaceAppRow(result.app_id);
        setConsent({
          appId: result.app_id,
          appName: row?.name ?? result.app_id,
          requested: result.new_permissions,
          alreadyGranted: row?.permissions_granted ?? [],
        });
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Install failed");
    } finally {
      setBusy(false);
    }
  }, []);

  return (
    <>
      <input
        ref={inputRef}
        type="file"
        accept=".taosapp,.zip"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) void handleFile(file);
        }}
      />
      <PillButton icon={Upload} aria-disabled={busy} onClick={() => { if (!busy) inputRef.current?.click(); }}>
        {busy ? "Importing…" : "Import app package"}
      </PillButton>
      {error && <p role="alert" className="m-0 mt-2 text-xs text-shell-danger">{error}</p>}
      {consent && (
        <PermissionConsent
          appId={consent.appId}
          appName={consent.appName}
          requested={consent.requested}
          alreadyGranted={consent.alreadyGranted}
          onAllow={() => {
            emitAppEvent(USERSPACE_APPS_CHANGED);
            setConsent(null);
          }}
          onDeny={() => setConsent(null)}
        />
      )}
    </>
  );
}

export default ImportAppButton;
