import { useCallback } from "react";
import { useInstalledOptionalApps } from "@/hooks/use-installed-optional-apps";
import { useProcessStore } from "@/stores/process-store";
import { getApp } from "@/registry/app-registry";
import { emitAppEvent, APP_OPTIONAL_CHANGED } from "@/lib/app-event-bus";
import { STUDIOS, COMMUNITY_STUDIOS, LAYOUT_CHIPS } from "./studios-data";
import { StudioHero, StudioCard, CommunityStudioCard, LayoutChipCard, SectionHeader } from "./studio-cards";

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
    <div className="flex flex-col gap-8 pb-8">
      {/* Hero */}
      <StudioHero studio={hero} installed={installed} onOpen={openStudio} onInstall={installStudio} />

      {/* taOS Studios grid */}
      <section aria-label="taOS Studios">
        <SectionHeader
          title="taOS Studios"
          sub="first-party, built and maintained by taOS"
          action="About studios"
        />
        <div className="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-4">
          {STUDIOS.map((s) => (
            <StudioCard key={s.id} studio={s} installed={installed} onOpen={openStudio} onInstall={installStudio} />
          ))}
        </div>
      </section>

      {/* Community Studios */}
      <section aria-label="Community Studios">
        <SectionHeader
          title="Community Studios"
          sub="made by people, shared like apps"
          action="See all"
        />
        <div className="flex gap-4 overflow-x-auto pb-2" style={{ scrollbarWidth: "none" }}>
          {COMMUNITY_STUDIOS.map((item) => (
            <CommunityStudioCard key={item.id} item={item} />
          ))}
        </div>
      </section>

      {/* Studio layouts */}
      <section aria-label="Studio layouts">
        <SectionHeader
          title="Studio layouts"
          sub="tune a studio, save the layout, share it"
          action="Share yours"
        />
        <div className="grid grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-3.5">
          {LAYOUT_CHIPS.map((chip) => (
            <LayoutChipCard key={chip.id} chip={chip} />
          ))}
        </div>
      </section>
    </div>
  );
}

export default StudiosView;
