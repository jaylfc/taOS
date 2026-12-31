/** Appearance, the theme part: Dark / Light / Follow the day as pictures, and
 *  the palette and theme choices. */
import { TAOS_THEME } from "@/stores/theme-mix";
import { type ReactNode } from "react";
import { Check } from "lucide-react";
import { themeInUseConfig, useThemeStore, choosePalette, chooseScheme, useThemeReadError } from "@/stores/theme-store";
import type { SchemeChoice } from "@/theme/colour-sets";
import { paletteSwatch } from "@/theme/palette-swatch";
import { Group, Problem, Row, Spot } from "./parts";
import { RadioRow } from "./RadioRow";
import { SchemePicture } from "./SchemePicture";
import type { ThemeSave } from "./use-theme-save";

const SCHEMES: { id: SchemeChoice; label: string }[] = [
  { id: "dark", label: "Dark" },
  { id: "light", label: "Light" },
  { id: "auto", label: "Follow the day" },
];

const PALETTES: { id: string; label: string }[] = [
  { id: "own", label: "Theme's own colours" },
  { id: "graphite", label: "Graphite" },
  { id: "graphite-ice", label: "Graphite + Ice" },
  { id: "graphite-mono", label: "Graphite + Mono" },
  { id: "graphite-warm", label: "Graphite + Warm" },
];

const halves = ([ground, accent]: readonly [string, string]) => `linear-gradient(135deg, ${ground} 50%, ${accent} 50%)`;

export function AppearanceChoice({ saving, onChoose, between, children }: {
  saving: ThemeSave;
  onChoose: () => void;
  /** Stands between the pictures and the group. */
  between?: ReactNode;
  /** More rows for the group the colours are in. */
  children?: ReactNode;
}) {
  const activeThemeId = useThemeStore((s) => s.activeThemeId);
  const activePalette = useThemeStore((s) => s.activePalette);
  const activeScheme = useThemeStore((s) => s.activeScheme);
  const readError = useThemeReadError((s) => s.message);
  const isTaos = activeThemeId === TAOS_THEME;
  const ownPalette = activePalette === "own";
  const switchedOff = !isTaos && ownPalette;

  const chosenScheme = isTaos || !ownPalette ? (activeScheme as SchemeChoice) : null;
  const chosenPalette = activePalette;

  const handleScheme = (id: SchemeChoice) => {
    if (switchedOff) return;
    onChoose();
    void chooseScheme(id);
  };
  const handlePalette = (id: string) => {
    onChoose();
    void choosePalette(id);
  };

  return (
    <>
      <Spot id="appearance.mode" className="mb-6">
        <RadioRow
          label="Light or dark"
          testId="appearance-scheme"
          options={SCHEMES}
          value={chosenScheme}
          onPick={(id) => handleScheme(id as SchemeChoice)}
          className="grid grid-cols-3 gap-3 @xl:gap-8"
          optionClass="flex min-w-0 flex-col items-center gap-3 rounded-2xl"
          disabled={switchedOff}
          describedBy={switchedOff ? "scheme-disabled-hint" : undefined}
          render={(option, on) => (
            <>
              <SchemePicture set={activePalette === "own" ? "graphite" : activePalette} choice={option.id} chosen={on} disabled={switchedOff} />
              <span className={`flex items-center gap-1.5 text-center text-[13px] font-semibold ${switchedOff ? "text-shell-text/50" : on ? "text-accent-strong" : ""}`}>
                {on && <Check size={15} aria-hidden="true" className="shrink-0" />}
                {option.label}
              </span>
            </>
          )}
        />
        {switchedOff && (
          <p id="scheme-disabled-hint" className="mt-2 text-sm text-shell-text/70">This theme has its own colours. Choose a palette to use light or dark.</p>
        )}
      </Spot>
      {between}
      <Group label="Colours">
        <Row title="Palette" hint="For the whole web desktop" setting="appearance.theme">
          <RadioRow
            label="Palette"
            testId="appearance-palette"
            options={PALETTES}
            value={chosenPalette}
            onPick={(id) => handlePalette(id)}
            className="grid min-w-0 grid-cols-[repeat(5,minmax(0,4rem))] gap-1 @xl:gap-2"
            optionClass="flex min-w-0 flex-col items-center gap-1.5 rounded-xl py-1.5 min-h-[44px]"
            render={(option, on) => (
              <>
                <span
                  aria-hidden="true"
                  className={`size-[30px] rounded-full border border-solid border-shell-border-strong ${on ? "ring-2 ring-accent ring-offset-2 ring-offset-shell-bg" : ""}`}
                  style={{ background: halves(paletteSwatch(option.id, activeThemeId, themeInUseConfig())) }}
                />
                <span className={`text-xs ${on ? "font-semibold" : "text-shell-text/70"}`}>{option.label}</span>
              </>
            )}
          />
        </Row>
        {readError && <p role="alert" className="m-0 text-sm text-warning-text">{readError}</p>}
        {saving.unsaved === "colours" && <Problem>{saving.warning}</Problem>}
        {children}
      </Group>
    </>
  );
}
