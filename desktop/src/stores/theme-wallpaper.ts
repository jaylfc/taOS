/** Which wallpaper goes with a theme that is chosen, and the one to put back. */
import type { ThemeConfig } from "@/theme/theme-config";
import { BUILTIN_THEMES } from "@/theme/builtin-themes";
import { colourThemeId, parseColourThemeId, resolveColourTheme } from "@/theme/colour-sets";
import { useThemeStore, wallpaperFields, DEFAULT_WP } from "@/stores/theme-store";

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
export function applyThemeDefaultWallpaper(themeId: string, cfg: ThemeConfig) {
  const state = useThemeStore.getState();
  // Explicit user choice for this theme always wins, else the theme's declared
  // default, else the global default (never the previous theme's wallpaper).
  const remembered = state.wallpaperIdByTheme[themeId];
  const target = remembered ?? cfg.defaultWallpaperId ?? DEFAULT_WP.id;
  if (!target) return; // no positive reason to change the wallpaper
  if (target === state.wallpaperId) return; // already showing it
  const wp = state.getWallpapers().find((w) => w.id === target);
  if (!wp) {
    const web = webPictures.get(target);
    if (web) useThemeStore.setState(web);
    return;
  }
  if (target === remembered) {
    // Restoring the user's own pick: setWallpaper keeps the memory consistent.
    state.setWallpaper(target);
  } else {
    // Applying a default must not be recorded as an explicit user choice, so a
    // later genuine pick (or a changed theme default) still takes effect.
    useThemeStore.setState(wallpaperFields(wp, target));
  }
}

// Colour sets share one wallpaper: going from one to another leaves it alone.
// The choice is remembered whenever a set is left (under all three ids of the
// set), so that coming back from another theme can bring it back. LAST is for a
// set that never had one of its own.
const LAST = "colour-set:last";
// Pictures from the web are in no list, so their fields are kept as they were.
const webPictures = new Map<string, ReturnType<typeof wallpaperFields>>();

export function rememberWebPicture() {
  const s = useThemeStore.getState();
  if (!s.getWallpapers().some((w) => w.id === s.wallpaperId)) webPictures.set(s.wallpaperId, shownWallpaper());
}

export function rememberColourWallpaper(leaving: string) {
  const from = parseColourThemeId(leaving);
  if (!from) return;
  const s = useThemeStore.getState();
  const id = s.wallpaperId;
  const ids = (["dark", "light", "auto"] as const).map((c) => colourThemeId(from.set, c));
  useThemeStore.setState({
    wallpaperIdByTheme: { ...s.wallpaperIdByTheme, ...Object.fromEntries([...ids, LAST].map((k) => [k, id])) },
  });
}

export function bringBackColourWallpaper(themeId: string, leaving: string) {
  const s = useThemeStore.getState();
  const known = s.wallpaperIdByTheme[themeId] ?? s.wallpaperIdByTheme[LAST];
  // nothing remembered (after a reload): only the other theme's own wallpaper goes
  const own = s.themeDefaultWallpaperId[leaving] ?? builtinConfig(leaving)?.defaultWallpaperId;
  const target = known ?? (s.wallpaperId === own ? DEFAULT_WP.id : s.wallpaperId);
  if (target === s.wallpaperId) return;
  const wp = s.getWallpapers().find((w) => w.id === target);
  const fields = wp ? wallpaperFields(wp, target) : webPictures.get(target);
  if (fields) useThemeStore.setState(fields);
}

export const shownWallpaper = () => {
  const s = useThemeStore.getState();
  const names = Object.keys(wallpaperFields(DEFAULT_WP, "")) as (keyof ReturnType<typeof wallpaperFields>)[];
  return Object.fromEntries(names.map((k) => [k, s[k]])) as ReturnType<typeof wallpaperFields>;
};

/** The config behind a built-in theme id, a `-auto` one resolved for today. */
export function builtinConfig(themeId: string): ThemeConfig | undefined {
  return (resolveColourTheme(themeId) ?? BUILTIN_THEMES.find((t) => t.theme_id === themeId))?.config;
}
