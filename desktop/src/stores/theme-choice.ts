/** Choosing, previewing and restoring a theme. The store and the code that puts
 *  tokens on the page live in theme-store.ts, which re-exports these. */
import { create } from "zustand";
import type { ThemeConfig } from "@/theme/theme-config";
import { BUILTIN_THEMES } from "@/theme/builtin-themes";
import {
  DEFAULT_COLOUR_THEME_ID,
  colourThemeId,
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

function rememberWebPicture() {
  const s = useThemeStore.getState();
  if (!s.getWallpapers().some((w) => w.id === s.wallpaperId)) webPictures.set(s.wallpaperId, shownWallpaper());
}

function rememberColourWallpaper(leaving: string) {
  const from = parseColourThemeId(leaving);
  if (!from) return;
  const s = useThemeStore.getState();
  const id = s.wallpaperId;
  const ids = (["dark", "light", "auto"] as const).map((c) => colourThemeId(from.set, c));
  useThemeStore.setState({
    wallpaperIdByTheme: { ...s.wallpaperIdByTheme, ...Object.fromEntries([...ids, LAST].map((k) => [k, id])) },
  });
}

function bringBackColourWallpaper(themeId: string, leaving: string) {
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

const shownWallpaper = () => {
  const s = useThemeStore.getState();
  const names = Object.keys(wallpaperFields(DEFAULT_WP, "")) as (keyof ReturnType<typeof wallpaperFields>)[];
  return Object.fromEntries(names.map((k) => [k, s[k]])) as ReturnType<typeof wallpaperFields>;
};

/** The config behind a built-in theme id, a `-auto` one resolved for today. */
export function builtinConfig(themeId: string): ThemeConfig | undefined {
  return (resolveColourTheme(themeId) ?? BUILTIN_THEMES.find((t) => t.theme_id === themeId))?.config;
}

let _priorConfig: ThemeConfig | null = null;
let _previewing = false;
// Set from Keep until it is saved: puts back what the person had before it.
let _undoKeep: (() => void) | null = null;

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
    else show(cfg);
  });
}

// The config whose tokens are on the page. Everything here goes through these
// two, so it says what is really shown, which the theme in use need not be.
let _shown: ThemeConfig | null = null;
function show(cfg: ThemeConfig) {
  _shown = cfg;
  applyThemeConfig(cfg);
}
function showBase() {
  _shown = null;
  revertTheme();
}

export function previewTheme(cfg: ThemeConfig, priorCfg: ThemeConfig | null) {
  _priorConfig = priorCfg;
  _previewing = true;
  _undoKeep = null;
  show(cfg);
}

/** Back to the theme from before the preview, also after a Keep that was not saved. */
export function revertPreview() {
  if (_undoKeep) _undoKeep();
  else if (_priorConfig) show(_priorConfig);
  else showBase();
  _priorConfig = null;
  _previewing = false;
  _undoKeep = null;
}

function undoTo(prior: ThemeConfig | null) {
  const { activeThemeId, wallpaperIdByTheme } = useThemeStore.getState();
  const wallpaper = shownWallpaper();
  return () => {
    // by its id: "follow the day" may have turned since
    const cfg = builtinConfig(activeThemeId) ?? prior;
    if (cfg) show(cfg);
    else showBase();
    useThemeStore.setState({ ...wallpaper, activeThemeId, wallpaperIdByTheme });
  };
}

// Re-apply the persisted active theme at app boot. Best-effort: any failure
// (network, unreadable pref, unknown theme) leaves what is on the page. A pref
// that reads fine and names nothing means the person never chose: they get
// Graphite dark, and nothing is written for them.
export async function restoreActiveTheme(): Promise<void> {
  // a theme chosen while this reads is newer than what is read
  const asked = _choice;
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
    if (!cfg || asked !== _choice) return;

    show(cfg);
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

/** The newest choice, when it could not be saved. Kept here, not in the page
 *  that made it: it is still true after that page is left and opened again. */
export const useUnsavedTheme = create<{ unsaved: { id: string; cfg: ThemeConfig; undo: (() => void) | null } | null }>(() => ({ unsaved: null }));
export const dismissUnsavedTheme = () => useUnsavedTheme.setState({ unsaved: null });
// every choice takes a number: only the newest one's answer is heard
let _choice = 0;

/** Puts the choice that was not saved back on the page, if another preview has
 *  taken its place since, and with it the way back it had. */
export function showUnsaved() {
  const { unsaved } = useUnsavedTheme.getState();
  if (!unsaved) return;
  if (_shown !== unsaved.cfg) show(unsaved.cfg);
  _undoKeep = unsaved.undo;
  _priorConfig = null;
  _previewing = false;
}

/** Makes a theme the person's choice. A colour set is applied here; it keeps the
 *  wallpaper of the set before it, or brings back its own when it follows another
 *  theme. Any other theme has already been previewed on the page.
 *  Resolves false when the choice could not be saved. */
export function keepTheme(themeId: string, cfg = builtinConfig(themeId)!): Promise<boolean> {
  const colourSet = Boolean(cfg.colourSet);
  // the same one again: it is shown, as it was, before it is kept
  const unsaved = useUnsavedTheme.getState().unsaved;
  if (!colourSet && unsaved?.id === themeId) {
    showUnsaved();
    cfg = unsaved.cfg;
  }
  const choice = ++_choice;
  dismissUnsavedTheme();
  const undo = colourSet ? null : _previewing ? undoTo(_priorConfig) : _undoKeep;
  _undoKeep = undo;
  _priorConfig = null;
  _previewing = false;
  _kept.forEach((listener) => listener());
  watchSystemScheme();
  const leaving = useThemeStore.getState().activeThemeId;
  rememberWebPicture();
  rememberColourWallpaper(leaving);
  if (colourSet) show(cfg);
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
  else if (!parseColourThemeId(leaving)) bringBackColourWallpaper(themeId, leaving);
  // persist active theme id
  return fetch("/api/preferences/themes", {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ active_theme_id: themeId }),
  }).then((r) => r.ok, () => false).then((saved) => {
    if (saved && _undoKeep === undo) _undoKeep = null;
    if (!saved && choice === _choice) useUnsavedTheme.setState({ unsaved: { id: themeId, cfg, undo } });
    return saved;
  });
}
