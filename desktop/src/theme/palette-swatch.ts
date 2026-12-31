/** Ground and accent of a palette, for its circle in Settings. */
import { TAOS_THEME } from "@/stores/theme-mix";
import type { ThemeConfig } from "./theme-config";
import { COLOUR_SETS } from "./colour-sets";

// what the base sheet shows for a theme that names none itself
const BASE = ["#1d1d1f", "#8b92a3"] as const;

export function paletteSwatch(palette: string, themeId: string, theme: ThemeConfig | null): readonly [string, string] {
  // taOS has no colours of its own beside Graphite's
  const set = COLOUR_SETS.find((c) => c.id === (palette === "own" && themeId === TAOS_THEME ? "graphite" : palette));
  if (set) return [set.data.swatches.dark[0]!, set.data.swatches.dark[2]!];
  // from the theme itself: the page shows the palette in use
  const tokens = theme?.tokens ?? {};
  return [tokens["--color-shell-bg"] ?? BASE[0], tokens["--color-accent"] ?? BASE[1]];
}
