import { create } from "zustand";
import type { ThemeConfig } from "@/theme/theme-config";
import { ALLOWED_TOKENS } from "@/theme/theme-config";
import { BUILTIN_THEMES } from "@/theme/builtin-themes";
import { randomId } from "@/lib/uid";

// Wallpapers are split into (image, fallback) pairs rather than a single
// background-shorthand so CSS media queries can control background-size
// per viewport (cover on desktop, contain on mobile so the full image is
// visible instead of cropped at the edges).

export interface Wallpaper {
  id: string;
  label: string;
  image: string; // desktop background-image (empty for animated wallpapers)
  mobileImage?: string; // portrait-cropped variant, falls back to `image` if absent
  fallback: string; // background-color used as a fallback colour behind the image
  // "image" = CSS background (url/gradient); "animated" = a live render component
  // selected by `component`. Defaults to "image" when absent.
  kind?: "image" | "animated";
  // Render component id for animated wallpapers (e.g. "neural"). New animated
  // wallpapers register a renderer and reference it here.
  component?: string;
  // Optional default slogan overlaid (centered) on top of this wallpaper. null /
  // absent = no slogan. The overlay is generic, not tied to any wallpaper kind;
  // the user can toggle it off. Styling (colour/size/effects) defaults for now.
  overlayText?: string | null;
  // Optional light-scheme variants. When the active theme reads as light, these
  // are used instead so the wallpaper inverts with the theme. Fall back to the
  // dark image when absent.
  lightImage?: string;
  lightMobileImage?: string;
  lightFallback?: string;
  // tsk-eklkjk: per-size picture files for this wallpaper, keyed "WxH" -> CSS
  // url(...), split by scheme. When present, the desktop, the phone shell and
  // the Settings thumbnail pick the file that fits the viewport with
  // pickWallpaperFile() instead of using the single `image`/`lightImage`. The
  // six shapes on disk: 1080x2400, 3440x1440, 3840x1200, 3840x2160, 3840x2400,
  // 5120x1440, plus a 480px-wide thumb.jpg for the picker tiles.
  files?: { dark: Record<string, string>; light: Record<string, string> };
  thumb?: string; // small picture for the picker tile (never the 4K file)
}

// Section of wallpaper items shown in the picker, grouped by source.
export interface WallpaperSection {
  id: string;
  label: string;
  items: Wallpaper[];
}

// tsk-eklkjk: build the per-size picture map for one of the five owner-requested
// wallpapers. The files live at static/wallpapers/<id>/<dark|light>-<WxH>.jpg
// (six shapes) with a 480px-wide thumb.jpg for the picker tiles. Kept here so
// the catalogue stays declarative and the six sizes are spelled once.
const WP_SIZES = [
  "1080x2400",
  "3440x1440",
  "3840x1200",
  "3840x2160",
  "3840x2400",
  "5120x1440",
] as const;
function wallpaperFiles(id: string, fallbackDark: string, fallbackLight: string) {
  const dark: Record<string, string> = {};
  const light: Record<string, string> = {};
  for (const s of WP_SIZES) {
    dark[s] = `url('/static/wallpapers/${id}/dark-${s}.jpg')`;
    light[s] = `url('/static/wallpapers/${id}/light-${s}.jpg')`;
  }
  return {
    files: { dark, light },
    // A sensible default image (the 4K dark) for contexts that do not call
    // pickWallpaperFile, plus the fallback colours behind the picture.
    image: `url('/static/wallpapers/${id}/dark-3840x2160.jpg')`,
    lightImage: `url('/static/wallpapers/${id}/light-3840x2160.jpg')`,
    fallback: fallbackDark,
    lightFallback: fallbackLight,
    thumb: `url('/static/wallpapers/${id}/thumb.jpg')`,
  };
}

const WALLPAPERS: Wallpaper[] = [
  {
    id: "graphite",
    label: "Graphite",
    // The original neural-brain wallpaper regraded to neutral graphite (taOS is
    // baked into the artwork). The animated/custom configurable wallpaper is a
    // follow-up (tsParticles); this static image is the screenshot-ready default.
    image: "url('/static/wallpaper-graphite.png')",
    mobileImage: "url('/static/wallpaper-graphite-mobile.png')",
    fallback: "#141415",
    // Inverted variant (light field, dark network) for the light theme.
    lightImage: "url('/static/wallpaper-graphite-light.png')",
    lightMobileImage: "url('/static/wallpaper-graphite-light-mobile.png')",
    lightFallback: "#eef0f3",
    kind: "image",
  },
  {
    id: "neural-live",
    label: "Neural (Live)",
    // Configurable live particle-network (tsParticles). Theme-aware: it derives
    // its colours from the active scheme, so it inverts with the theme.
    image: "",
    fallback: "#141415",
    lightFallback: "#eef0f3",
    kind: "animated",
    component: "particles",
    overlayText: "taOS",
  },
  {
    id: "default",
    label: "Classic",
    image: "url('/static/wallpaper.png')",
    mobileImage: "url('/static/wallpaper-mobile.png')",
    fallback: "#1a1b2e",
  },
  {
    id: "deep-indigo",
    label: "Deep Indigo",
    image: "linear-gradient(160deg, #1a1b2e 0%, #1e2140 40%, #252848 100%)",
    fallback: "#1a1b2e",
  },
  {
    id: "midnight",
    label: "Midnight Blue",
    image: "linear-gradient(135deg, #0f0c29 0%, #302b63 50%, #24243e 100%)",
    fallback: "#0f0c29",
  },
  {
    id: "aurora",
    label: "Aurora",
    image: "linear-gradient(135deg, #0f2027 0%, #203a43 40%, #2c5364 100%)",
    fallback: "#0f2027",
  },
  {
    id: "dusk",
    label: "Dusk",
    image: "linear-gradient(135deg, #1a1a2e 0%, #16213e 40%, #0f3460 100%)",
    fallback: "#1a1a2e",
  },
  {
    id: "forest",
    label: "Forest",
    image: "linear-gradient(160deg, #0d1b0e 0%, #1a2f1a 40%, #1e3a1e 100%)",
    fallback: "#0d1b0e",
  },
  {
    id: "ocean",
    label: "Ocean",
    image: "linear-gradient(160deg, #0a192f 0%, #0d2847 40%, #112d4e 100%)",
    fallback: "#0a192f",
  },
  {
    id: "charcoal",
    label: "Charcoal",
    image: "linear-gradient(180deg, #1c1c1c 0%, #2d2d2d 100%)",
    fallback: "#1c1c1c",
  },
  {
    id: "gunmetal",
    label: "Gunmetal",
    image: "linear-gradient(165deg, #16181f 0%, #1f232c 50%, #252a35 100%)",
    fallback: "#16181f",
  },
  // tsk-eklkjk: the five owner-requested wallpapers. Each carries per-size
  // picture files (dark + light) that pickWallpaperFile() matches to the
  // viewport, so an ultrawide gets the ultrawide picture and a phone the
  // portrait one. The fallback colours sit behind the picture (and letterbox
  // the fit/center modes), sampled from each picture's dominant tone.
  {
    id: "fjord",
    label: "Fjord",
    ...wallpaperFiles("fjord", "#052623", "#d6f0e8"),
    kind: "image",
  },
  {
    id: "dune",
    label: "Dune",
    ...wallpaperFiles("dune", "#321013", "#fee7d4"),
    kind: "image",
  },
  {
    id: "flow",
    label: "Flow",
    ...wallpaperFiles("flow", "#17161b", "#eeedf2"),
    kind: "image",
  },
  {
    id: "mesh",
    label: "Mesh",
    ...wallpaperFiles("mesh", "#1d1d24", "#e3e2e8"),
    kind: "image",
  },
  {
    id: "terrain",
    label: "Terrain",
    ...wallpaperFiles("terrain", "#0e0e10", "#f0eff4"),
    kind: "image",
  },
];

// Default wallpaper for taOS Dark: the animated graphite field.
const DEFAULT_WP = WALLPAPERS.find((w) => w.id === "graphite") ?? WALLPAPERS[0]!;

// Live store fields that describe a wallpaper, derived from its definition.
// Shared by the user-facing setWallpaper (which also records the choice) and
// the theme-switch default applier (which must not record a user choice).
function wallpaperFields(wp: Wallpaper, id: string) {
  return {
    wallpaperId: id,
    wallpaperImage: wp.image,
    wallpaperMobileImage: wp.mobileImage ?? wp.image,
    wallpaperFallback: wp.fallback,
    wallpaperLightImage: wp.lightImage ?? "",
    wallpaperLightMobileImage: wp.lightMobileImage ?? wp.lightImage ?? "",
    wallpaperLightFallback: wp.lightFallback ?? wp.fallback,
    // tsk-eklkjk: the per-size picture files (dark + light) so a consumer can
    // pick the picture that fits the viewport with pickWallpaperFile(). Undefined
    // for the wallpapers that ship a single image (they have no files map).
    wallpaperFiles: wp.files,
    wallpaperKind: wp.kind ?? "image",
    wallpaperComponent: wp.component ?? null,
    wallpaperOverlayText: wp.overlayText ?? null,
  } as const;
}

// The slogan-overlay toggle persists locally so a clean desktop survives a
// reload. Best-effort: any storage failure falls back to "on".
const SLOGAN_KEY = "taos-wallpaper-slogan";
function loadSloganPref(): boolean {
  try {
    return localStorage.getItem(SLOGAN_KEY) !== "off";
  } catch {
    return true;
  }
}

// User-tunable parameters for animated (live) wallpapers, persisted locally.
// density: particle-count target; speed: drift speed; glow: node bloom radius.
export interface WallpaperParams {
  density: number;
  speed: number;
  glow: number;
}
export const DEFAULT_WALLPAPER_PARAMS: WallpaperParams = { density: 200, speed: 0.5, glow: 6 };
const PARAMS_KEY = "taos-wallpaper-params";
function loadWallpaperParams(): WallpaperParams {
  try {
    const raw = localStorage.getItem(PARAMS_KEY);
    if (raw) return { ...DEFAULT_WALLPAPER_PARAMS, ...JSON.parse(raw) };
  } catch {
    // best-effort
  }
  return { ...DEFAULT_WALLPAPER_PARAMS };
}

// Reduce-effects / performance mode (#58): kills GPU-heavy compositing (backdrop
// blur, big shadows, continuous animations) for low-end devices. Persisted; the
// data-perf root attribute (applied in App.tsx) drives the CSS in tokens.css.
const REDUCE_EFFECTS_KEY = "taos-reduce-effects";
function loadReduceEffects(): boolean {
  try {
    return localStorage.getItem(REDUCE_EFFECTS_KEY) === "on";
  } catch {
    return false;
  }
}

// Per-device wallpaper fit preference: the right fit depends on the physical
// screen's aspect ratio, so it must NOT be keyed to the user account. A stable
// device id is minted once per browser profile and stored in localStorage;
// the fit preference is then keyed on that id so switching devices never
// overwrites another device's choice.
const DEVICE_ID_KEY = "taos-wallpaper-device-id";
function getDeviceId(): string {
  let id = localStorage.getItem(DEVICE_ID_KEY);
  if (!id) {
    id = randomId();
    localStorage.setItem(DEVICE_ID_KEY, id);
  }
  return id;
}
export const WALLPAPER_FIT_OPTIONS = ["fill", "fit", "stretch", "center", "tile"] as const;
export type WallpaperFit = (typeof WALLPAPER_FIT_OPTIONS)[number];
const WALLPAPER_FIT_KEY = "taos-wallpaper-fit:";
function wallpaperFitKey(): string {
  return WALLPAPER_FIT_KEY + getDeviceId();
}
export function loadWallpaperFit(): WallpaperFit {
  try {
    const raw = localStorage.getItem(wallpaperFitKey());
    if (raw && WALLPAPER_FIT_OPTIONS.includes(raw as WallpaperFit)) return raw as WallpaperFit;
  } catch {
    // best-effort
  }
  return "fill";
}

// How the app-type indicator badge renders on app icons: a filled circular
// chip ("badge"), a per-type outline ring ("outline"), or nothing ("off").
// Persisted so a clean desktop survives a reload. Mirrors loadWallpaperFit.
export const APP_TYPE_INDICATOR_OPTIONS = ["badge", "outline", "off"] as const;
export type AppTypeIndicator = (typeof APP_TYPE_INDICATOR_OPTIONS)[number];
const APP_TYPE_INDICATOR_KEY = "taos-app-type-indicator";
export function loadAppTypeIndicator(): AppTypeIndicator {
  try {
    const raw = localStorage.getItem(APP_TYPE_INDICATOR_KEY);
    if (raw && APP_TYPE_INDICATOR_OPTIONS.includes(raw as AppTypeIndicator)) return raw as AppTypeIndicator;
  } catch {
    // best-effort
  }
  return "badge";
}

interface ThemeStore {
  wallpaperId: string;
  wallpaperImage: string;
  wallpaperMobileImage: string;
  wallpaperFallback: string;
  // Light-scheme variants (empty when the wallpaper has none). The desktop uses
  // these when `scheme` is "light", so the wallpaper inverts with the theme.
  wallpaperLightImage: string;
  wallpaperLightMobileImage: string;
  wallpaperLightFallback: string;
  // tsk-eklkjk: per-size picture files (dark + light) of the active wallpaper,
  // or undefined for wallpapers that ship a single image. Consumers feed this to
  // pickWallpaperFile() with the viewport in device pixels.
  wallpaperFiles: { dark: Record<string, string>; light: Record<string, string> } | undefined;
  scheme: "light" | "dark";
  wallpaperKind: "image" | "animated";
  wallpaperComponent: string | null;
  wallpaperOverlayText: string | null;
  showOverlayText: boolean;
  wallpaperParams: WallpaperParams;
  showDesktopIcons: boolean;
  reduceEffects: boolean;
  wallpaperFit: WallpaperFit;
  appTypeIndicator: AppTypeIndicator;
  structure: Record<string, { variant?: string } & Record<string, unknown>>;
  effects: { module: string; params?: Record<string, unknown> }[];

  activeThemeId: string;
  wallpaperByTheme: Record<string, string>;
  themeDefaultWallpaper: Record<string, string>;
  themeDefaultWallpaperId: Record<string, string>;
  // Per-theme memory of the wallpaper id the user last picked while that theme
  // was active. Lets a theme switch restore the wallpaper that was in use for
  // the target theme rather than inheriting the previous theme's wallpaper.
  wallpaperIdByTheme: Record<string, string>;

  setWallpaper: (id: string) => void;
  toggleOverlayText: () => void;
  setWallpaperParam: (key: keyof WallpaperParams, value: number) => void;
  setWallpaperFit: (fit: WallpaperFit) => void;
  setAppTypeIndicator: (mode: AppTypeIndicator) => void;
  toggleDesktopIcons: () => void;
  setReduceEffects: (on: boolean) => void;
  getWallpapers: () => Wallpaper[];
  getWallpapersBySection: () => WallpaperSection[];
}

export const useThemeStore = create<ThemeStore>((set, get) => ({
  wallpaperId: DEFAULT_WP.id,
  wallpaperImage: DEFAULT_WP.image,
  wallpaperMobileImage: DEFAULT_WP.mobileImage ?? DEFAULT_WP.image,
  wallpaperFallback: DEFAULT_WP.fallback,
  wallpaperLightImage: DEFAULT_WP.lightImage ?? "",
  wallpaperLightMobileImage: DEFAULT_WP.lightMobileImage ?? DEFAULT_WP.lightImage ?? "",
  wallpaperLightFallback: DEFAULT_WP.lightFallback ?? DEFAULT_WP.fallback,
  wallpaperFiles: DEFAULT_WP.files,
  scheme: "dark",
  wallpaperKind: DEFAULT_WP.kind ?? "image",
  wallpaperComponent: DEFAULT_WP.component ?? null,
  wallpaperOverlayText: DEFAULT_WP.overlayText ?? null,
  showOverlayText: loadSloganPref(),
  wallpaperParams: loadWallpaperParams(),
  showDesktopIcons: true,
  reduceEffects: loadReduceEffects(),
  wallpaperFit: loadWallpaperFit(),
  appTypeIndicator: loadAppTypeIndicator(),
  structure: {},
  effects: [],

  activeThemeId: "default",
  wallpaperByTheme: {},
  themeDefaultWallpaper: {},
  themeDefaultWallpaperId: {},
  wallpaperIdByTheme: {},

  setWallpaper(id) {
    const wp = WALLPAPERS.find((w) => w.id === id);
    if (wp) {
      set((s) => ({
        ...wallpaperFields(wp, id),
        // An explicit pick is remembered for the active theme so switching away
        // and back restores it instead of the target theme's default.
        wallpaperIdByTheme: { ...s.wallpaperIdByTheme, [s.activeThemeId]: id },
      }));
    }
  },

  toggleOverlayText() {
    set((s) => {
      const next = !s.showOverlayText;
      try {
        localStorage.setItem(SLOGAN_KEY, next ? "on" : "off");
      } catch {
        // best-effort
      }
      return { showOverlayText: next };
    });
  },

  setWallpaperParam(key, value) {
    set((s) => {
      const wallpaperParams = { ...s.wallpaperParams, [key]: value };
      try {
        localStorage.setItem(PARAMS_KEY, JSON.stringify(wallpaperParams));
      } catch {
        // best-effort
      }
      return { wallpaperParams };
    });
  },

  toggleDesktopIcons() {
    set((s) => ({ showDesktopIcons: !s.showDesktopIcons }));
  },

  setReduceEffects(on) {
    try {
      localStorage.setItem(REDUCE_EFFECTS_KEY, on ? "on" : "off");
    } catch {
      // best-effort
    }
    set({ reduceEffects: on });
  },

  setWallpaperFit(fit) {
    try {
      localStorage.setItem(wallpaperFitKey(), fit);
    } catch {
      // best-effort
    }
    set({ wallpaperFit: fit });
  },

  setAppTypeIndicator(mode) {
    try {
      localStorage.setItem(APP_TYPE_INDICATOR_KEY, mode);
    } catch {
      // best-effort
    }
    set({ appTypeIndicator: mode });
  },

  getWallpapers: () => WALLPAPERS,

  getWallpapersBySection: () => {
    const state = get();
    // The theme's declared default wallpaper id, or the global fallback.
    const themeDefaultId =
      state.themeDefaultWallpaperId[state.activeThemeId] || "graphite";
    const themeDefaultWp =
      WALLPAPERS.find((w) => w.id === themeDefaultId) ??
      WALLPAPERS.find((w) => w.id === "graphite");

    const sections: WallpaperSection[] = [
      {
        id: "themeDefault",
        label: "Theme default",
        items: themeDefaultWp ? [themeDefaultWp] : [],
      },
      {
        id: "builtin",
        label: "Built-in",
        // Deduplicate: if the theme-default is a builtin, don't show it twice.
        items: WALLPAPERS.filter(
          (w) => !themeDefaultWp || w.id !== themeDefaultWp.id
        ),
      },
      {
        id: "user",
        label: "Your wallpapers",
        items: [], // C3 fills this in
      },
      {
        id: "online",
        label: "Browse online",
        items: [], // C4 fills this in
      },
    ];
    return sections;
  },
}));

let _applied: string[] = []; // token keys currently set, for revert

// Decide whether a theme reads as light or dark from its window-body colour,
// so the light-scheme compatibility layer in tokens.css (which inverts the
// hardcoded white overlays apps still use) keys off one attribute. Works for
// the builtin Light theme and any agent-generated light theme alike.
function schemeFromBg(bg: string | undefined): "light" | "dark" {
  if (!bg) return "dark"; // no override (default theme) -> the dark base CSS
  let r: number, g: number, b: number;
  const hex = bg.trim().match(/^#([0-9a-fA-F]{6})$/);
  if (hex) {
    const n = parseInt(hex[1]!, 16);
    [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  } else {
    const m = bg.match(/rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/i);
    if (!m) return "dark";
    [r, g, b] = [+m[1]!, +m[2]!, +m[3]!];
  }
  const luminance = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  return luminance > 0.55 ? "light" : "dark";
}

// Safari/WebKit leaves backdrop-filter elements (dock, top bar, modals,
// widgets) on stale GPU compositing layers when the theme custom properties
// on :root change at runtime: the layer keeps its old raster until something
// forces a re-composite (scroll, resize, screenshot), so on a theme switch it
// can flash black on the live screen even though screenshots look correct
// (the screenshot path forces a full raster). Dropping backdrop-filter for a
// frame via [data-theme-switching] (see tokens.css) forces WebKit to rebuild
// every backdrop layer against the new tokens. No-op outside the browser.
export function forceCompositingRepaint() {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.setAttribute("data-theme-switching", "");
  void root.offsetHeight; // flush the filter:none state before restoring it
  const clear = () => root.removeAttribute("data-theme-switching");
  // Two nested rAFs let one frame paint with the filter off before restoring it.
  if (typeof requestAnimationFrame === "function") {
    requestAnimationFrame(() => requestAnimationFrame(clear));
  }
  // rAF is paused on a hidden/background tab, which would otherwise leave the
  // attribute (and the backdrop-filter:none rule) stuck until the tab is shown.
  // A timer guarantees cleanup regardless; removeAttribute is idempotent.
  setTimeout(clear, 250);
}

// Safari/WebKit (not Chromium, not Gecko) is the only engine that drops or
// staleifies backdrop-filter compositing layers while a tab is hidden, so this
// guard is scoped to WebKit. Detect Safari's engine: AppleWebKit present, but
// not Chrome/Chromium/Edge (which also report AppleWebKit in their UA).
export function isWebKit(): boolean {
  if (typeof navigator === "undefined") return false;
  const ua = navigator.userAgent;
  return /AppleWebKit/.test(ua) && !/Chrome|Chromium|Crios|Edg|Android/.test(ua);
}

// WebKit leaves backdrop-filter surfaces (windows, dock, top bar, the agent
// chat panel) blank/black when a tab is hidden then shown again, because rAF is
// paused while hidden so the theme-switch repaint never runs. Re-run the same
// repaint nudge when the page becomes visible again. Scoped to WebKit so other
// engines never pay a needless repaint on focus/visibility. Idempotent.
let _webkitRepaintGuardsInstalled = false;
export function installWebkitRepaintGuards() {
  if (_webkitRepaintGuardsInstalled) return;
  if (typeof document === "undefined" || typeof window === "undefined") return;
  if (!isWebKit()) return; // only Safari/WebKit needs (and pays for) this
  _webkitRepaintGuardsInstalled = true;
  const onVisible = () => {
    if (document.visibilityState === "visible") forceCompositingRepaint();
  };
  document.addEventListener("visibilitychange", onVisible);
  // bfcache restore (persisted) also restores a stale layer; ignore the normal
  // first-load pageshow (persisted=false), which doesn't need a repaint.
  window.addEventListener("pageshow", (e) => {
    if ((e as PageTransitionEvent).persisted) forceCompositingRepaint();
  });
}

export function applyThemeConfig(cfg: ThemeConfig) {
  revertTheme({ silent: true }); // applyThemeConfig owns the single repaint below
  const root = document.documentElement;
  for (const [k, v] of Object.entries(cfg.tokens || {})) {
    if (ALLOWED_TOKENS.has(k) && typeof v === "string") {
      root.style.setProperty(k, v);
      _applied.push(k);
    }
  }
  const scheme = schemeFromBg(cfg.tokens?.["--color-shell-bg"]);
  root.dataset.scheme = scheme;
  useThemeStore.setState({ structure: cfg.structure || {}, effects: cfg.effects || [], scheme });
  forceCompositingRepaint();
}

export function revertTheme(opts?: { silent?: boolean }) {
  const root = document.documentElement;
  for (const k of _applied) root.style.removeProperty(k);
  _applied = [];
  root.dataset.scheme = "dark"; // base shell is dark
  useThemeStore.setState({ structure: {}, effects: [], scheme: "dark" });
  // Skip when called from applyThemeConfig (which repaints once after applying
  // the new tokens) so a theme switch does not force two reflows.
  if (!opts?.silent) forceCompositingRepaint();
}

export function setWallpaperForActiveTheme(value: string) {
  const { activeThemeId, wallpaperByTheme } = useThemeStore.getState();
  useThemeStore.setState({ wallpaperByTheme: { ...wallpaperByTheme, [activeThemeId]: value } });
}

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
  const wp = WALLPAPERS.find((w) => w.id === target);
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

export function resolveWallpaper(): string {
  const { activeThemeId, wallpaperByTheme, themeDefaultWallpaper } = useThemeStore.getState();
  return wallpaperByTheme[activeThemeId] ?? themeDefaultWallpaper[activeThemeId] ?? "";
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
