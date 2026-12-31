/** Which wallpaper goes with a theme that is chosen, and the one to put back. */
import type { ThemeConfig } from "@/theme/theme-config";
import { BUILTIN_THEMES } from "@/theme/builtin-themes";
import { resolveColourTheme } from "@/theme/colour-sets";
import { useThemeStore, wallpaperFields, DEFAULT_WP } from "@/stores/theme-store";
import { TAOS_THEME } from "@/stores/theme-mix";
import { rememberedWallpaper, withWallpaper } from "@/stores/wallpaper-memory";

// Apply the right wallpaper to the live desktop when the user actively SWITCHES
// to a theme (chooseTheme). This is symmetric: switching away from a theme that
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
export function applyThemeDefaultWallpaper(themeId: string, cfg: ThemeConfig, leaving?: string) {
  const state = useThemeStore.getState();
  // Explicit user choice for this theme always wins, else the theme's declared
  // default, else the global default (never the previous theme's wallpaper).
  const remembered = rememberedWallpaper(state.wallpaperIdByTheme, themeId, state.activePalette);
  // taOS has no wallpaper of its own: with nothing remembered it only takes away
  // the one that came with the theme before it.
  const cameWithTheme = state.wallpaperId === (state.themeDefaultWallpaperId[leaving ?? ""] ?? builtinConfig(leaving ?? "")?.defaultWallpaperId);
  if (themeId === TAOS_THEME && !remembered && !cameWithTheme) return;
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

// Pictures from the web are in no list, so their fields are kept as they were.
const WEB_KEY = "taos-wallpaper-web";
function loadWebPictures(): Map<string, ReturnType<typeof wallpaperFields>> {
  try {
    const raw = localStorage.getItem(WEB_KEY);
    if (raw) return new Map(Object.entries(JSON.parse(raw) as Record<string, ReturnType<typeof wallpaperFields>>));
  } catch { /* best-effort */ }
  return new Map();
}
const webPictures = loadWebPictures();
function saveWebPictures() {
  try { localStorage.setItem(WEB_KEY, JSON.stringify(Object.fromEntries(webPictures))); } catch { /* best-effort */ }
}

/** Keeps the fields of a picture from the web, so it can be put back later. */
export function rememberWebPicture() {
  const s = useThemeStore.getState();
  if (!s.getWallpapers().some((w) => w.id === s.wallpaperId)) {
    webPictures.set(s.wallpaperId, shownWallpaper());
    saveWebPictures();
  }
}

/** Notes the wallpaper shown for the theme that is being left, unless it only
 *  came with that theme. */
export function rememberWallpaperOf(leaving: string, palette: string) {
  rememberWebPicture();
  const s = useThemeStore.getState();
  if (s.wallpaperId === (s.themeDefaultWallpaperId[leaving] ?? builtinConfig(leaving)?.defaultWallpaperId)) return;
  useThemeStore.setState({ wallpaperIdByTheme: withWallpaper(s.wallpaperIdByTheme, leaving, palette, s.wallpaperId) });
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
