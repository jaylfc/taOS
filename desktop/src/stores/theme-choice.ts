/** Choosing, previewing and restoring a theme. The store and the code that puts
 *  tokens on the page live in theme-store.ts, which re-exports these. */
import type { ThemeConfig } from "@/theme/theme-config";
import { BUILTIN_THEMES } from "@/theme/builtin-themes";
import {
  DEFAULT_COLOUR_THEME_ID,
  parseColourThemeId,
  resolveColourTheme,
  systemSchemeQuery,
} from "@/theme/colour-sets";
import {
  useThemeStore,
  applyThemeConfig,
  revertTheme,
  wallpaperFields,
  DEFAULT_WP,
} from "@/stores/theme-store";

// Apply the right wallpaper to the live desktop when the user actively SWITCHES
// to a theme (keepTheme). This is symmetric: switching away from a theme that
// set its own wallpaper (e.g. Indigo -> neural-live) back to Dark/Light must not
// leave neural-live stuck. Resolution order:
//   1. a wallpaper the user explicitly picked for the target theme, else
//   2. the target theme's declared defaultWallpaperId, else
//   3. the global default wallpaper (never the previous theme's).
//
// On BOOT/restore this is deliberately NOT called. The user's chosen wallpaper
// is persisted separately (PUT /api/desktop/settings) and restored by
// useSessionPersistence, and that persisted choice is authoritative. A theme's
// declared default is applied (and thus persisted) when the user switches to
// the theme, so it already survives restore through that persisted value.
// Re-applying the theme default on boot would override a wallpaper the user
// later picked while on the theme, which is exactly the "wallpaper always
// resets" report in #1603 -- so the user's persisted pick now wins.
function applyThemeDefaultWallpaper(themeId: string, cfg: ThemeConfig) {
  const state = useThemeStore.getState();
  // Explicit user choice for this theme always wins, else the theme's declared
  // default, else the global default (never the previous theme's wallpaper).
  const remembered = state.wallpaperIdByTheme[themeId];
  const target = remembered ?? cfg.defaultWallpaperId ?? DEFAULT_WP.id;
  if (!target) return; // no positive reason to change the wallpaper
  if (target === state.wallpaperId) return; // already showing it
  const wp = state.getWallpapers().find((w) => w.id === target);
  if (!wp) return;
  if (target === remembered) {
    // Restoring the user's own pick: setWallpaper keeps the memory consistent.
    state.setWallpaper(target);
  } else {
    // Applying a default must not be recorded as an explicit user choice, so a
    // later genuine pick (or a changed theme default) still takes effect.
    useThemeStore.setState(wallpaperFields(wp, target));
  }
}

/** The config behind a built-in theme id, a `-auto` one resolved for today. */
export function builtinConfig(themeId: string): ThemeConfig | undefined {
  return (resolveColourTheme(themeId) ?? BUILTIN_THEMES.find((t) => t.theme_id === themeId))?.config;
}

let _priorConfig: ThemeConfig | null = null;
let _previewing = false;

// Follow the day: one listener for the life of the page. A change of the system
// setting only re-applies tokens; it saves nothing and moves no wallpaper.
let _watched: MediaQueryList | null = null;
function watchSystemScheme() {
  if (_watched) return;
  _watched = systemSchemeQuery();
  _watched?.addEventListener?.("change", () => {
    const { activeThemeId } = useThemeStore.getState();
    if (parseColourThemeId(activeThemeId)?.choice !== "auto") return;
    const cfg = resolveColourTheme(activeThemeId)!.config;
    // an open preview stays; reverting it then lands on today's scheme
    if (_previewing) _priorConfig = cfg;
    else applyThemeConfig(cfg);
  });
}

export function previewTheme(cfg: ThemeConfig, priorCfg: ThemeConfig | null) {
  _priorConfig = priorCfg;
  _previewing = true;
  applyThemeConfig(cfg);
}

export function revertPreview() {
  if (_priorConfig) applyThemeConfig(_priorConfig);
  else revertTheme();
  _priorConfig = null;
  _previewing = false;
}

// Re-apply the persisted active theme at app boot. Best-effort: any failure
// (network, unreadable pref, unknown theme) leaves what is on the page. A pref
// that reads fine and names nothing means the person never chose: they get
// Graphite dark, and nothing is written for them.
export async function restoreActiveTheme(): Promise<void> {
  try {
    const res = await fetch("/api/preferences/themes", { credentials: "include" });
    if (!res.ok) return;
    const pref = (await res.json()) as { active_theme_id?: string } | null;
    const themeId = pref?.active_theme_id || DEFAULT_COLOUR_THEME_ID;
    watchSystemScheme();

    let cfg = builtinConfig(themeId);
    if (!cfg) {
      const tRes = await fetch("/api/themes", { credentials: "include" });
      if (tRes.ok) {
        const themes = (await tRes.json()) as { theme_id: string; config: ThemeConfig }[];
        cfg = themes.find((t) => t.theme_id === themeId)?.config;
      }
    }
    if (!cfg) return;

    applyThemeConfig(cfg);
    useThemeStore.setState({
      activeThemeId: themeId,
      themeDefaultWallpaper: {
        ...useThemeStore.getState().themeDefaultWallpaper,
        ...(cfg.wallpaper ? { [themeId]: cfg.wallpaper } : {}),
      },
      themeDefaultWallpaperId: {
        ...useThemeStore.getState().themeDefaultWallpaperId,
        ...(cfg.defaultWallpaperId
          ? { [themeId]: cfg.defaultWallpaperId }
          : {}),
      },
    });
    // Do NOT apply the theme's default wallpaper here: useSessionPersistence
    // restores the user's persisted wallpaper, which is authoritative (#1603).
    // The theme default was already persisted when the theme was selected.
  } catch {
    // best-effort: ignore
  }
}

const _kept = new Set<() => void>();
/** Told whenever a theme is chosen, so a preview left open elsewhere can end. */
export function onThemeKept(listener: () => void): () => void {
  _kept.add(listener);
  return () => { _kept.delete(listener); };
}

/** Makes a theme the person's choice. A colour set is applied here and leaves
 *  the wallpaper alone; any other theme has already been previewed on the page.
 *  Resolves false when the choice could not be saved. */
export function keepTheme(themeId: string, cfg = builtinConfig(themeId)!): Promise<boolean> {
  _priorConfig = null;
  _previewing = false;
  _kept.forEach((listener) => listener());
  watchSystemScheme();
  const colourSet = Boolean(cfg.colourSet);
  if (colourSet) applyThemeConfig(cfg);
  useThemeStore.setState({
    activeThemeId: themeId,
    themeDefaultWallpaper: {
      ...useThemeStore.getState().themeDefaultWallpaper,
      ...(cfg.wallpaper ? { [themeId]: cfg.wallpaper } : {}),
    },
    themeDefaultWallpaperId: {
      ...useThemeStore.getState().themeDefaultWallpaperId,
      ...(cfg.defaultWallpaperId
        ? { [themeId]: cfg.defaultWallpaperId }
        : {}),
    },
  });
  if (!colourSet) applyThemeDefaultWallpaper(themeId, cfg);
  // persist active theme id
  return fetch("/api/preferences/themes", {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ active_theme_id: themeId }),
  }).then((r) => r.ok, () => false);
}
