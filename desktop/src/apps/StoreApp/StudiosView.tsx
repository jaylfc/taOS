import { useCallback } from "react";
import { useInstalledOptionalApps } from "@/hooks/use-installed-optional-apps";
import { useProcessStore } from "@/stores/process-store";
import { getApp } from "@/registry/app-registry";
import { emitAppEvent, APP_OPTIONAL_CHANGED } from "@/lib/app-event-bus";
import { STUDIOS, COMMUNITY_STUDIOS, LAYOUT_CHIPS } from "./studios-data";
import { StudioHero, StudioRow, StudioLine, StudioSection } from "./studio-cards";

/* ------------------------------------------------------------------
   StudiosView
   ------------------------------------------------------------------ */

export function StudiosView() {
  const hero = STUDIOS.find((s) => s.id === "coding-studio")!;
  const installed = useInstalledOptionalApps();
  const openWindow = useProcessStore((s) => s.openWindow);

  const openStudio = useCallback(
    (appId: string) => {
      const app = getApp(appId);
      if (app) openWindow(appId, app.defaultSize);
    },
    [openWindow],
  );

  const installStudio = useCallback(async (appId: string) => {
    const res = await fetch(`/api/apps/optional/${encodeURIComponent(appId)}/install`, {
      method: "POST",
      headers: { Accept: "application/json" },
    });
    if (!res.ok) throw new Error(`install failed (${res.status})`);
    // Re-fetch the installed set so the card flips to Open and the launcher
    // surfaces the studio at once.
    emitAppEvent(APP_OPTIONAL_CHANGED, appId);
  }, []);

  return (
    <div className="flex flex-col gap-6">
      <StudioHero studio={hero} installed={installed} onOpen={openStudio} onInstall={installStudio} />
      <StudioSection title="taOS Studios" sub="First-party, built and maintained by taOS.">
        {STUDIOS.map((s) => (
          <StudioRow key={s.id} studio={s} installed={installed} onOpen={openStudio} onInstall={installStudio} />
        ))}
      </StudioSection>
      {/* Sharing is not built yet: these are shown as examples, with nothing to press. */}
      <StudioSection title="Community Studios" sub="Examples. Sharing studios is not available yet.">
        {COMMUNITY_STUDIOS.map((c) => <StudioLine key={c.id} id={c.id} name={c.name} line={`${c.parent}. ${c.description}`} />)}
      </StudioSection>
      <StudioSection title="Studio layouts" sub="Examples. Saved layouts are not available yet.">
        {LAYOUT_CHIPS.map((c) => <StudioLine key={c.id} id={c.id} name={c.name} line={`${c.parent}, by ${c.author}`} />)}
      </StudioSection>
    </div>
  );
}

export default StudiosView;
