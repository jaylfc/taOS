/** The four colour sets of the native desktop, each dark and light. The JSON
 *  files in data/ are byte copies of the native theme.json files. */
import graphite from "./data/graphite.json";
import ice from "./data/graphite-ice.json";
import warm from "./data/graphite-warm.json";
import mono from "./data/graphite-mono.json";
import { LIGHT_TOKENS, type BuiltinTheme } from "../builtin-themes";
import { tokensFor, type SchemeName } from "./convert";

export type { SchemeName } from "./convert";
export type SchemeChoice = SchemeName | "auto";

export const COLOUR_SETS = [
  { id: "graphite", label: "Graphite", data: graphite },
  { id: "graphite-ice", label: "Ice", data: ice },
  { id: "graphite-warm", label: "Warm", data: warm },
  { id: "graphite-mono", label: "Mono", data: mono },
];

/** What a person who never chose a theme gets. */
export const DEFAULT_COLOUR_THEME_ID = "graphite-dark";

const SCHEME_LABEL: Record<SchemeChoice, string> = { dark: "dark", light: "light", auto: "follow the day" };

export const colourThemeId = (set: string, choice: SchemeChoice) => `${set}-${choice}`;

/** The set and scheme choice a theme id names, or null for any other theme. */
export function parseColourThemeId(themeId: string): { set: string; choice: SchemeChoice } | null {
  const m = themeId.match(/^(.+)-(dark|light|auto)$/);
  if (!m || !COLOUR_SETS.some((s) => s.id === m[1])) return null;
  return { set: m[1]!, choice: m[2] as SchemeChoice };
}

const DAY_QUERY = "(prefers-color-scheme: dark)";
export const systemSchemeQuery = () =>
  typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia(DAY_QUERY) : null;
export const systemScheme = (): SchemeName => (systemSchemeQuery()?.matches === false ? "light" : "dark");

/** Shadows and the dialog scrim are not colours of a set: the light themes take
 *  the ones taOS Light already has, the dark ones keep the base sheet's. */
const LIGHT_DEPTH = Object.fromEntries(
  Object.entries(LIGHT_TOKENS).filter(([k]) => k.startsWith("--shadow-") || k === "--color-shell-scrim"),
);

function build(set: (typeof COLOUR_SETS)[number], scheme: SchemeName): BuiltinTheme {
  return {
    theme_id: colourThemeId(set.id, scheme),
    name: `${set.label} ${SCHEME_LABEL[scheme]}`,
    builtin: true,
    config: {
      tokens: { ...tokensFor(set.data.colors[scheme], scheme), ...(scheme === "light" ? LIGHT_DEPTH : {}) },
      structure: {},
      effects: [],
      requires: ["assistant", "launcher"],
      colourSet: set.id,
    },
  };
}

/** The eight concrete themes. */
export const COLOUR_THEMES: BuiltinTheme[] = COLOUR_SETS.flatMap((s) => [build(s, "dark"), build(s, "light")]);

/** The theme behind a colour set id, `-auto` resolved by the system setting. */
export function resolveColourTheme(themeId: string): BuiltinTheme | undefined {
  const parsed = parseColourThemeId(themeId);
  if (!parsed) return undefined;
  const scheme = parsed.choice === "auto" ? systemScheme() : parsed.choice;
  return COLOUR_THEMES.find((t) => t.theme_id === colourThemeId(parsed.set, scheme));
}
