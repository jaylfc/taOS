import type { ThemeConfig } from "@/theme/theme-config";
import { ALLOWED_TOKENS } from "@/theme/theme-config";
import {
  colourThemeId,
  parseColourThemeId,
  resolveColourTheme,
  type SchemeChoice,
} from "@/theme/colour-sets";

/** taOS itself. An installed theme may be called "taos", but no theme id can hold an "@". */
export const TAOS_THEME = "@taos";

export type ThemeScheme = "dark" | "light" | "auto";

export interface ThemeChoice {
  themeId: string;
  themeCfg: ThemeConfig;
  palette: string;
  scheme: ThemeScheme;
}

// Tokens that describe shape, spacing, shadow and type rather than colour.
// Every token in ALLOWED_TOKENS is in exactly one of these two groups.
export const SHAPE_TOKENS = new Set<string>([
  "--spacing-topbar-h",
  "--spacing-dock-h",
  "--spacing-dock-padding",
  "--spacing-window-radius",
  "--spacing-dock-radius",
  "--shadow-window",
  "--shadow-window-unfocused",
  "--shadow-dock",
  "--shadow-card",
  "--shadow-card-hover",
  "--font-ui",
  "--font-mono",
]);


export const COLOUR_TOKENS = new Set<string>(
  [...ALLOWED_TOKENS].filter((t) => !SHAPE_TOKENS.has(t)),
);

const VALID_PALETTES = new Set<string>([
  "own",
  "graphite",
  "graphite-ice",
  "graphite-mono",
  "graphite-warm",
]);

const VALID_SCHEMES = new Set<string>(["dark", "light", "auto"]);

function isTaos(themeId: string): boolean {
  return themeId === TAOS_THEME;
}

function cloneCfg(cfg: ThemeConfig): ThemeConfig {
  return {
    tokens: { ...(cfg.tokens || {}) },
    structure: cfg.structure ? { ...cfg.structure } : {},
    effects: Array.isArray(cfg.effects) ? [...cfg.effects] : [],
    requires: Array.isArray(cfg.requires) ? [...cfg.requires] : [],
    wallpaper: cfg.wallpaper ?? null,
    defaultWallpaperId: cfg.defaultWallpaperId,
    colourSet: cfg.colourSet,
  };
}

export function mixTheme(choice: ThemeChoice): ThemeConfig {
  if (isTaos(choice.themeId)) {
    const set = choice.palette === "own" ? "graphite" : choice.palette;
    const id = colourThemeId(set, choice.scheme as SchemeChoice);
    const resolved = resolveColourTheme(id);
    return cloneCfg(resolved!.config);
  }
  // Another theme, the older taOS Dark ("default") among them: that one has no
  // tokens and shows the base sheet until a palette is chosen.
  if (choice.palette === "own") {
    return cloneCfg(choice.themeCfg);
  }
  const set = choice.palette;
  const setId = colourThemeId(set, choice.scheme as SchemeChoice);
  const setCfg = resolveColourTheme(setId)!.config;
  const out: ThemeConfig = {
    tokens: {},
    structure: choice.themeCfg.structure ? { ...choice.themeCfg.structure } : {},
    effects: Array.isArray(choice.themeCfg.effects) ? [...choice.themeCfg.effects] : [],
    requires: Array.isArray(choice.themeCfg.requires) ? [...choice.themeCfg.requires] : [],
    wallpaper: choice.themeCfg.wallpaper ?? null,
    defaultWallpaperId: choice.themeCfg.defaultWallpaperId,
    colourSet: set,
  };
  // non-colour tokens from the theme
  for (const [k, v] of Object.entries(choice.themeCfg.tokens || {})) {
    if (SHAPE_TOKENS.has(k)) out.tokens[k] = v;
  }
  // all colour tokens from the set
  for (const [k, v] of Object.entries(setCfg.tokens || {})) {
    if (COLOUR_TOKENS.has(k)) out.tokens[k] = v;
  }
  return out;
}

export function readChoice(pref: unknown): { themeId: string; palette: string; scheme: ThemeScheme } {
  const p = (pref && typeof pref === "object" ? pref : {}) as Record<string, unknown>;
  const id = typeof p.active_theme_id === "string" ? p.active_theme_id : "";
  const paletteField = typeof p.palette === "string" ? p.palette : "";
  const schemeField = typeof p.scheme === "string" ? p.scheme : "";

  const parsed = parseColourThemeId(id);
  if (parsed) {
    const palette = VALID_PALETTES.has(paletteField)
      ? paletteField
      : parsed.set === "graphite"
        ? "own"
        : parsed.set;
    return { themeId: TAOS_THEME, palette, scheme: parsed.choice as ThemeScheme };
  }
  if (id === "default") {
    const palette = VALID_PALETTES.has(paletteField) ? paletteField : "own";
    const scheme = VALID_SCHEMES.has(schemeField) ? (schemeField as ThemeScheme) : "dark";
    return { themeId: "default", palette, scheme };
  }
  if (id === "") {
    return { themeId: TAOS_THEME, palette: "own", scheme: "dark" };
  }
  const palette = VALID_PALETTES.has(paletteField) ? paletteField : "own";
  const scheme = VALID_SCHEMES.has(schemeField) ? (schemeField as ThemeScheme) : "dark";
  return { themeId: id, palette, scheme };
}

export function writeChoice(choice: { themeId: string; palette: string; scheme: string }): {
  active_theme_id: string;
  palette: string;
  scheme: string;
} {
  const active_theme_id =
    choice.themeId === TAOS_THEME
      ? colourThemeId(choice.palette === "own" ? "graphite" : choice.palette, choice.scheme as SchemeChoice)
      : choice.themeId;
  return { active_theme_id, palette: choice.palette, scheme: choice.scheme };
}
