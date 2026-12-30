import { useCallback, useState } from "react";
import { emitAppEvent, APP_OPTIONAL_CHANGED } from "@/lib/app-event-bus";
import { installRefusal } from "@/lib/userspace-apps";

/** Installs an optional studio and keeps the reason when it is refused. */
export function useStudioInstall() {
  const [installError, setInstallError] = useState<string | null>(null);
  const installStudio = useCallback(async (appId: string) => {
    setInstallError(null);
    const res = await fetch(`/api/apps/optional/${encodeURIComponent(appId)}/install`, {
      method: "POST",
      headers: { Accept: "application/json" },
    });
    if (!res.ok) {
      const message = await installRefusal(res);
      setInstallError(message);
      throw new Error(message);
    }
    // Re-fetch the installed set so the card flips to Open and the launcher
    // surfaces the studio at once.
    emitAppEvent(APP_OPTIONAL_CHANGED, appId);
  }, []);

  return { installError, installStudio };
}
