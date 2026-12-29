// The ids of the wallpapers the theme store registers. Kept in its own module
// so the theme tests (and anything else that only needs the id list) can check
// a wallpaper is registered without importing the whole store and its jsdom
// side effects. theme-store.ts is the source of truth; this list must match its
// WALLPAPERS array (a test pins the two together).

export const WALLPAPER_IDS = [
  "graphite",
  "neural-live",
  "default",
  "deep-indigo",
  "midnight",
  "aurora",
  "dusk",
  "forest",
  "ocean",
  "charcoal",
  "gunmetal",
  // tsk-eklkjk: the five owner-requested wallpapers, each with per-size picture
  // files (dark + light) picked by viewport with pickWallpaperFile().
  "fjord",
  "dune",
  "flow",
  "mesh",
  "terrain",
  // the taOS looks (taos-looks.ts), with and without the name
  "neural-taos",
  "neural-plain",
  "flow-taos",
  "flow-plain",
  "mesh-taos",
  "mesh-plain",
  "terrain-taos",
  "terrain-plain",
  "fjord-taos",
  "dune-taos",
] as const;

export type WallpaperId = (typeof WALLPAPER_IDS)[number];