import { TAOS_THEME } from "@/stores/theme-mix";

/** Which wallpaper goes with which theme, kept in this browser so that a reload
 *  does not forget it. taOS remembers one per palette, and the last one it had. */
const KEY = "taos-wallpaper-by-theme";

export function loadWallpaperMemory(): Record<string, string> {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    if (v && typeof v === "object" && !Array.isArray(v)) return v as Record<string, string>;
  } catch { /* best-effort */ }
  return {};
}

export function saveWallpaperMemory(memory: Record<string, string>) {
  try {
    localStorage.setItem(KEY, JSON.stringify(memory));
  } catch { /* best-effort */ }
}

/** The memory with this wallpaper noted for the theme; it is saved as well. */
export function withWallpaper(memory: Record<string, string>, themeId: string, palette: string, id: string) {
  const next = { ...memory, [themeId]: id };
  if (themeId === TAOS_THEME) next[`${TAOS_THEME}:${palette}`] = id;
  saveWallpaperMemory(next);
  return next;
}

export function rememberedWallpaper(memory: Record<string, string>, themeId: string, palette: string) {
  return (themeId === TAOS_THEME ? memory[`${TAOS_THEME}:${palette}`] : undefined) ?? memory[themeId];
}
