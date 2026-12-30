/** Choosing, previewing and restoring a theme. The store and the code that puts
 *  tokens on the page live in theme-store.ts, which re-exports these. */
import { create } from "zustand";
import type { ThemeConfig } from "@/theme/theme-config";
import { DEFAULT_COLOUR_THEME_ID, parseColourThemeId, resolveColourTheme, systemSchemeQuery } from "@/theme/colour-sets";
import { useThemeStore, applyThemeConfig, revertTheme } from "@/stores/theme-store";
import {
  applyThemeDefaultWallpaper,
  bringBackColourWallpaper,
  builtinConfig,
  rememberColourWallpaper,
  rememberWebPicture,
  shownWallpaper,
} from "@/stores/theme-wallpaper";
import { useSchemeKnown } from "@/hooks/use-scheme-sync";

export { builtinConfig };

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
  sayCovered();
}
function showBase() {
  _shown = null;
  revertTheme();
  sayCovered();
}
/** Whether a preview is on the page in place of the choice that was not saved. */
function sayCovered() {
  const { unsaved } = useUnsavedTheme.getState();
  useUnsavedTheme.setState({ covered: Boolean(unsaved && _previewing && _shown !== unsaved.cfg) });
}

export function previewTheme(cfg: ThemeConfig, priorCfg: ThemeConfig | null) {
  // not told: the one an open preview would go back to, else what is on the page
  _priorConfig = priorCfg ?? (_previewing ? _priorConfig : _shown);
  _previewing = true;
  _undoKeep = null;
  show(cfg);
}

/** Back to the theme from before the preview, also after a Keep that was not
 *  saved. A preview over a theme that was not saved goes back to that one. */
export function revertPreview() {
  const { unsaved } = useUnsavedTheme.getState();
  if (unsaved && _previewing && _shown !== unsaved.cfg) return showUnsaved();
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

// only the newest restore says the theme is on the page
let _restore = 0;

// Re-apply the persisted active theme at app boot. Best-effort: any failure
// (network, unreadable pref, unknown theme) leaves what is on the page. A pref
// that reads fine and names nothing means the person never chose: they get
// Graphite dark, and nothing is written for them.
export async function restoreActiveTheme(): Promise<void> {
  const reading = ++_restore;
  useSchemeKnown.setState({ themeKnown: false });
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
  } finally {
    // read or not, what the page shows now is the person's desktop
    if (reading === _restore) useSchemeKnown.setState({ themeKnown: true });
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
// `undo` goes back to the last theme known to be saved.
export const useUnsavedTheme = create<{
  unsaved: { id: string; cfg: ThemeConfig; undo: (() => void) | null } | null;
  covered: boolean;
}>(() => ({ unsaved: null, covered: false }));
export const dismissUnsavedTheme = () => useUnsavedTheme.setState({ unsaved: null, covered: false });
// every choice takes a number: only the newest one's answer is heard
let _choice = 0;
// The choices since the last one known to be saved, oldest first, each with the
// way back to what was there before it. Which save worked is not known until it
// answers, so the way back is worked out when it is taken.
let _since: { choice: number; back: () => void }[] = [];
// What Go back last undid: an older save still on its way may yet have worked.
let _undone: typeof _since = [];
function goBack() {
  _since[0]?.back();
  _undone = _since;
  _since = [];
}
/** A choice that was gone back from turns out to be the saved one: it is put on,
 *  as what was there before the choice after it. */
function savedAfterAll(choice: number) {
  const at = _undone.findIndex((entry) => entry.choice === choice);
  const next = _undone[at + 1];
  if (at < 0 || !next || _choice !== _undone[_undone.length - 1]!.choice) return;
  next.back();
  _undone = _undone.slice(at + 1);
}

/** Puts the choice that was not saved back on the page, if another preview has
 *  taken its place since, and with it the way back it had. */
export function showUnsaved() {
  const { unsaved } = useUnsavedTheme.getState();
  if (!unsaved) return;
  _previewing = false;
  if (_shown !== unsaved.cfg) show(unsaved.cfg);
  else sayCovered();
  // a colour set has no preview bar to go back from
  _undoKeep = parseColourThemeId(unsaved.id) ? null : unsaved.undo;
  _priorConfig = null;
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
  _since.push({ choice, back: undoTo(_previewing ? _priorConfig : _shown) });
  // a colour set has no preview bar to go back from
  const undo = colourSet ? null : goBack;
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
    if (saved) {
      _since = _since.filter((entry) => entry.choice > choice);
      savedAfterAll(choice);
      if (choice === _choice) _undoKeep = null;
    }
    if (!saved && choice === _choice) {
      useUnsavedTheme.setState({ unsaved: { id: themeId, cfg, undo: goBack } });
      sayCovered();
    }
    return saved;
  });
}
