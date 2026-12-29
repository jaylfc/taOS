import { useState } from "react";
import { Segmented } from "@/components/look";
import { useThemeStore, APP_TYPE_INDICATOR_OPTIONS, WALLPAPER_FIT_OPTIONS } from "@/stores/theme-store";
import { AppearanceChoice } from "./AppearanceChoice";
import { LockPictureChoice } from "./LockPictureChoice";
import { MoreThemes } from "./MoreThemes";
import { Row } from "./parts";
import { RadioRow } from "./RadioRow";
import { ReduceMotionRow } from "./ReduceMotionRow";
import { useThemeSave } from "./use-theme-save";
import { WallpaperChoice } from "./WallpaperChoice";

const FITS = WALLPAPER_FIT_OPTIONS.map((id) => ({ id, label: id.charAt(0).toUpperCase() + id.slice(1) }));
const INDICATOR_WORDS: Record<string, string> = { badge: "Badges", outline: "Outlines", off: "Off" };
const INDICATORS = APP_TYPE_INDICATOR_OPTIONS.map((id) => ({ id, label: INDICATOR_WORDS[id] ?? "Off" }));

export function ThemesPanel() {
  const [previewId, setPreviewId] = useState<string | null>(null);
  const saving = useThemeSave();
  const fit = useThemeStore((s) => s.wallpaperFit);
  const setFit = useThemeStore((s) => s.setWallpaperFit);
  const indicator = useThemeStore((s) => s.appTypeIndicator);
  const setIndicator = useThemeStore((s) => s.setAppTypeIndicator);

  return (
    <section aria-label="Appearance">
      <AppearanceChoice saving={saving} onChoose={() => setPreviewId(null)} between={<><WallpaperChoice /><LockPictureChoice /></>}>
        <Row title="Wallpaper fit" setting="appearance.fit" hint="How the picture fills the screen">
          <Segmented label="Wallpaper fit" options={FITS} value={fit} onPick={setFit} />
        </Row>
        <ReduceMotionRow setting="appearance.reduceMotion" />
        <Row title="App type indicators" setting="appearance.indicators" hint="Whether an app is a taOS, Linux, Android, web, container or agent-built app">
          <RadioRow
            label="App type indicators"
            testId="app-type-indicators"
            options={INDICATORS}
            value={indicator}
            onPick={setIndicator}
            className="flex gap-1 rounded-full bg-shell-surface-active p-[3px]"
            optionClass="rounded-full"
            render={(option, on) => (
              <span className={`flex h-[30px] items-center rounded-full px-3.5 text-[13px] font-semibold max-md:h-[38px] ${on ? "bg-shell-bg ring-1 ring-shell-border-strong" : "text-shell-text/70"}`}>{option.label}</span>
            )}
          />
        </Row>
      </AppearanceChoice>
      <MoreThemes saving={saving} previewId={previewId} onPreview={setPreviewId} />
    </section>
  );
}
