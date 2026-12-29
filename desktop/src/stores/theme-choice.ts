/** Choosing, previewing and restoring a theme. The store and the code that puts
 *  tokens on the page live in theme-store.ts, which re-exports these. */
import type { ThemeConfig } from "@/theme/theme-config";
import { BUILTIN_THEMES } from "@/theme/builtin-themes";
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

let _priorConfig: ThemeConfig | null = null;

export function previewTheme(cfg: ThemeConfig, priorCfg: ThemeConfig | null) {
  _priorConfig = priorCfg;
  applyThemeConfig(cfg);
}

export function revertPreview() {
  if (_priorConfig) applyThemeConfig(_priorConfig);
  else revertTheme();
  _priorConfig = null;
}

// Re-apply the persisted active theme at app boot. Best-effort: any failure
// (network, missing pref, unknown theme) leaves the default theme in place.
export async function restoreActiveTheme(): Promise<void> {
  try {
    const res = await fetch("/api/preferences/themes", { credentials: "include" });
    if (!res.ok) return;
    const pref = (await res.json()) as { active_theme_id?: string } | null;
    const themeId = pref?.active_theme_id;
    if (!themeId || themeId === "default") return;

    let cfg: ThemeConfig | undefined = BUILTIN_THEMES.find((t) => t.theme_id === themeId)?.config;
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

export function keepTheme(themeId: string, cfg: ThemeConfig) {
  _priorConfig = null;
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
  applyThemeDefaultWallpaper(themeId, cfg);
  // persist active theme id
  void fetch("/api/preferences/themes", {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ active_theme_id: themeId }),
  }).catch(() => {});
}
