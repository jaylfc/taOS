/** Choosing, previewing and restoring a theme. The store and the code that puts
 *  tokens on the page live in theme-store.ts, which re-exports these. */
import { create } from "zustand";
import type { ThemeConfig } from "@/theme/theme-config";
import { parseColourThemeId, systemSchemeQuery } from "@/theme/colour-sets";
import { loadWallpaperMemory, saveWallpaperMemory } from "@/stores/wallpaper-memory";
import { mixTheme, readChoice, writeChoice, TAOS_THEME, type ThemeChoice, type ThemeScheme } from "@/stores/theme-mix";
import { useThemeStore, applyThemeConfig, revertTheme } from "@/stores/theme-store";
import {
  applyThemeDefaultWallpaper,
  builtinConfig,
  rememberWallpaperOf,
  rememberWebPicture,
  shownWallpaper,
} from "@/stores/theme-wallpaper";
import { useSchemeKnown } from "@/hooks/use-scheme-sync";

export { builtinConfig };

/** What taOS itself brings: nothing of its own, its colours are the palette's. */
const TAOS_CFG = builtinConfig("default")!;
// The whole choice in use, with the theme's config as it was read.
let _current: ThemeChoice | null = null;
let _priorConfig: ThemeConfig | null = null;
let _previewing = false;
// Set from Keep until it is saved: puts back what the person had before it.
let _undoKeep: (() => void) | null = null;

// Follow the day: one listener for the life of the page. A change of the system
// setting only re-applies tokens; it saves nothing and moves no wallpaper.
let _watched: MediaQueryList | null = null;
function watchSystemScheme() {
  // every call of matchMedia gives a new object, so never compare them
  if (_watched) return;
  _watched = systemSchemeQuery();
  _watched?.addEventListener?.("change", () => {
    const c = currentChoice();
    if (c?.scheme !== "auto") return;
    const cfg = mixTheme(c);
    // an open preview stays; reverting it then lands on today's scheme
    if (_previewing) _priorConfig = cfg;
    else show(cfg);
  });
}

const storeChoice = () => {
  const s = useThemeStore.getState();
  return { themeId: s.activeThemeId, palette: s.activePalette, scheme: s.activeScheme };
};

/** The choice in use, or null when its theme is an installed one not read yet. */
function currentChoice(): ThemeChoice | null {
  const now = storeChoice();
  const themeCfg = _current?.themeId === now.themeId ? _current.themeCfg : knownConfig(now.themeId);
  if (!themeCfg) return null;
  _current = { ...now, themeCfg };
  return _current;
}
const knownConfig = (themeId: string) => (themeId === TAOS_THEME ? TAOS_CFG : builtinConfig(themeId));

/** The config of the theme in use, without the palette. */
export const themeInUseConfig = (): ThemeConfig | null => currentChoice()?.themeCfg ?? null;

/** A colour set id means taOS with that palette and scheme, never a theme. */
function fromColourSet(themeId: string): ThemeChoice | null {
  const parsed = parseColourThemeId(themeId);
  return parsed && { themeId: TAOS_THEME, themeCfg: TAOS_CFG, palette: parsed.set === "graphite" ? "own" : parsed.set, scheme: parsed.choice };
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

/** Shows a theme with the palette in use. `inUseCfg` is the config of the theme in
 *  use, for when it was not read here yet. */
export function previewTheme(themeId: string, cfg: ThemeConfig, inUseCfg?: ThemeConfig | null) {
  const now = storeChoice();
  const c = currentChoice() ?? (inUseCfg ? { ...now, themeCfg: inUseCfg } : null);
  if (!_previewing) _priorConfig = c ? mixTheme(c) : _shown;
  _previewing = true;
  _undoKeep = null;
  show(mixTheme(fromColourSet(themeId) ?? { ...now, themeId, themeCfg: cfg }));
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

/** The way back to everything as it is now. */
function undoToNow() {
  const before = currentChoice();
  const { themeId, palette, scheme } = storeChoice();
  // a theme that was not read yet: what is on the page is all there is of it
  const shown = _previewing ? _priorConfig : _shown;
  const { wallpaperIdByTheme } = useThemeStore.getState();
  const wallpaper = shownWallpaper();
  return () => {
    _current = before;
    // mixed again: "follow the day" may have turned since
    const cfg = before ? mixTheme(before) : shown;
    if (cfg) show(cfg);
    else showBase();
    saveWallpaperMemory(wallpaperIdByTheme);
    useThemeStore.setState({ ...wallpaper, wallpaperIdByTheme, activeThemeId: themeId, activePalette: palette, activeScheme: scheme });
  };
}

// only the newest restore says the theme is on the page
let _restore = 0;
// Set while the page does not show what is saved, because it is still being read
// or could not be: `saved` is as much as is known of it. Nothing may be saved
// over it then, only a theme that the person chooses.
let _unread: { saved: ReturnType<typeof readChoice> | null } | null = null;
let _restoring: Promise<void> = Promise.resolve();

// Re-apply the persisted choice at app boot. Best-effort: any failure (network,
// unreadable pref, unknown theme) leaves what is on the page. A pref that reads
// fine and names nothing means the person never chose: they get taOS in Graphite
// dark, and nothing is written for them.
export function restoreActiveTheme(): Promise<void> {
  return (_restoring = restore());
}

async function restore(): Promise<void> {
  const reading = ++_restore;
  useSchemeKnown.setState({ themeKnown: false });
  // a theme chosen while this reads is newer than what is read
  const asked = _choice;
  _unread = { saved: null };
  try {
    const res = await fetch("/api/preferences/themes", { credentials: "include" });
    if (!res.ok) return;
    const saved = readChoice(await res.json());
    watchSystemScheme();
    if (asked === _choice) _unread = { saved };
    const themeCfg = await readConfig(saved.themeId);
    if (!themeCfg || asked !== _choice) return;

    _unread = null;
    _current = { ...saved, themeCfg };
    const mixed = mixTheme(_current);
    show(mixed);
    useThemeStore.setState({
      activeThemeId: saved.themeId,
      activePalette: saved.palette,
      activeScheme: saved.scheme,
      wallpaperIdByTheme: { ...loadWallpaperMemory(), ...useThemeStore.getState().wallpaperIdByTheme },
      ...withOwnWallpaper(saved.themeId, mixed),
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

/** A theme's config: known here, or read from the list of installed themes. */
async function readConfig(themeId: string): Promise<ThemeConfig | null> {
  const known = knownConfig(themeId);
  if (known) return known;
  const res = await fetch("/api/themes", { credentials: "include" });
  if (!res.ok) return null;
  const themes = (await res.json()) as { theme_id: string; config: ThemeConfig }[];
  return themes.find((t) => t.theme_id === themeId)?.config ?? null;
}

/** The store's notes of the wallpapers that come with themes, this one added. */
function withOwnWallpaper(themeId: string, cfg: ThemeConfig) {
  const { themeDefaultWallpaper, themeDefaultWallpaperId } = useThemeStore.getState();
  return {
    themeDefaultWallpaper: { ...themeDefaultWallpaper, ...(cfg.wallpaper ? { [themeId]: cfg.wallpaper } : {}) },
    themeDefaultWallpaperId: { ...themeDefaultWallpaperId, ...(cfg.defaultWallpaperId ? { [themeId]: cfg.defaultWallpaperId } : {}) },
  };
}

const _kept = new Set<() => void>();
/** Told whenever a theme is chosen, so a preview left open elsewhere can end. */
export function onThemeKept(listener: () => void): () => void {
  _kept.add(listener);
  return () => { _kept.delete(listener); };
}

/** The newest choice, when it could not be saved. Kept here, not in the page
 *  that made it: it is still true after that page is left and opened again. */
// `undo` goes back to the last choice known to be saved.
export const useUnsavedTheme = create<{
  unsaved: { kind: ChoiceKind; id: string; cfg: ThemeConfig; undo: (() => void) | null } | null;
  covered: boolean;
}>(() => ({ unsaved: null, covered: false }));
export const dismissUnsavedTheme = () => useUnsavedTheme.setState({ unsaved: null, covered: false });
type ChoiceKind = "theme" | "palette" | "scheme";

/** Why a palette or a scheme could not be put on, said beside the row. */
export const useThemeReadError = create<{ message: string | null }>(() => ({ message: null }));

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
  // a palette or scheme has no preview bar to go back from
  _undoKeep = unsaved.kind === "theme" ? unsaved.undo : null;
  _priorConfig = null;
}

/** Makes a theme the person's choice; the palette and scheme stay. Resolves false
 *  when it could not be saved. */
export function chooseTheme(themeId: string, cfg?: ThemeConfig): Promise<boolean> {
  const set = fromColourSet(themeId);
  if (set) return keep(set, "theme", TAOS_THEME);
  const themeCfg = cfg ?? knownConfig(themeId);
  if (!themeCfg) return Promise.resolve(false);
  return keep({ ...(_unread?.saved ?? storeChoice()), themeId, themeCfg }, "theme", themeId);
}

/** Changes the colours only: the theme in use stays, and so does the wallpaper. */
export const choosePalette = (palette: string) => change({ palette }, "palette", palette);
export const chooseScheme = (scheme: ThemeScheme) => change({ scheme }, "scheme", scheme);

async function change(part: Partial<ThemeChoice>, kind: ChoiceKind, value: string): Promise<boolean> {
  if (_unread) await _restoring;
  if (_unread) await restoreActiveTheme();
  if (_unread) return notRead();
  const c = currentChoice();
  if (c) return keep({ ...c, ...part }, kind, value);
  // the theme in use was not read yet: without it the page would lose its look
  const { themeId } = storeChoice();
  const themeCfg = await readConfig(themeId).catch(() => null);
  // another theme may have been chosen meanwhile; the newest one counts
  const now = currentChoice() ?? (themeCfg && storeChoice().themeId === themeId ? { ...storeChoice(), themeCfg } : null);
  if (now) return keep({ ...now, ...part }, kind, value);
  return notRead();
}
function notRead(): false {
  useThemeReadError.setState({ message: "Your theme could not be read. Try again, or choose a theme below." });
  return false;
}

async function keep(next: ThemeChoice, kind: ChoiceKind, value: string): Promise<boolean> {
  // the same one again: it is shown, as it was, before it is kept
  const { unsaved } = useUnsavedTheme.getState();
  if (unsaved?.kind === kind && unsaved.id === value) showUnsaved();
  const choice = ++_choice;
  _unread = null;
  dismissUnsavedTheme();
  useThemeReadError.setState({ message: null });
  _since.push({ choice, back: undoToNow() });
  // a palette or scheme has no preview bar to go back from
  _undoKeep = kind === "theme" ? goBack : null;
  _priorConfig = null;
  _previewing = false;
  _kept.forEach((listener) => listener());
  watchSystemScheme();
  const leaving = storeChoice();
  const cfg = mixTheme(next);
  const otherTheme = leaving.themeId !== next.themeId;
  if (otherTheme) rememberWallpaperOf(leaving.themeId, leaving.palette);
  else rememberWebPicture();
  _current = next;
  useThemeStore.setState({
    activeThemeId: next.themeId,
    activePalette: next.palette,
    activeScheme: next.scheme,
    ...withOwnWallpaper(next.themeId, cfg),
  });
  if (otherTheme) applyThemeDefaultWallpaper(next.themeId, cfg, leaving.themeId);
  show(cfg);
  return fetch("/api/preferences/themes", {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(writeChoice(next)),
  }).then((r) => r.ok, () => false).then((saved) => {
    if (saved) {
      _since = _since.filter((entry) => entry.choice > choice);
      savedAfterAll(choice);
      if (choice === _choice) _undoKeep = null;
    }
    if (!saved && choice === _choice) {
      useUnsavedTheme.setState({ unsaved: { kind, id: value, cfg, undo: goBack } });
      sayCovered();
    }
    return saved;
  });
}
