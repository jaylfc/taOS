// Resolve the picture file of a wallpaper that fits the current viewport, the
// way the native desktop's `taos-wallpaper path` does. Wallpapers that ship
// per-size picture files (dark + light) pick the one that matches the screen
// (same orientation, nearest aspect ratio, then the smallest large enough, else
// the largest of that ratio) and re-pick when the viewport changes.
//
// The viewport is measured in device pixels (CSS size x devicePixelRatio) so a
// 390x844 phone at 3x asks for the portrait picture, and a 3440x1440 ultrawide
// asks for a landscape one. Wallpapers without per-size files (the single-image
// ones) return { url: undefined } in the same render and the caller falls back
// to its plain image.
//
// A later pick is preloaded (Image + decode) before it replaces the old one, so
// the wallpaper never flashes a blank or a half-drawn image; a late load of an
// older choice never wins over a newer one. The first picture shows at once.

import { useEffect, useState } from "react";
import { pickWallpaperFile, type WallpaperFiles, type WallpaperScheme } from "@/stores/pick-wallpaper-file";

function viewportDevicePixels(): { width: number; height: number } {
  if (typeof window === "undefined") return { width: 1920, height: 1080 };
  const dpr = window.devicePixelRatio || 1;
  return {
    width: Math.round(window.innerWidth * dpr),
    height: Math.round(window.innerHeight * dpr),
  };
}

// Load a picture so the swap never flashes. `cssUrl` is the CSS url(...) text of
// the catalogue; an Image needs the bare address inside it. Settles on an error
// too: the caller swaps anyway rather than stay on the old picture.
function preload(cssUrl: string): Promise<void> {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => {
      img.decode().then(() => resolve(), () => resolve());
    };
    img.onerror = () => resolve();
    img.src = cssUrl.replace(/^url\(\s*(['"]?)(.*?)\1\s*\)$/, "$2");
  });
}

/**
 * Return `{ url }`: the CSS url(...) of the wallpaper picture that fits the
 * current viewport, or `{ url: undefined }` when the active wallpaper has no
 * per-size files (or an empty file map) so the caller uses its plain image.
 *
 * `files` is the active wallpaper's per-size picture maps and `scheme` the
 * active colour scheme; both come from the theme store at the call site.
 *
 * Behaviour:
 *   - When `files` is undefined the hook returns `{ url: undefined }` in the
 *     same render, never one paint later (no stale picture from the previous
 *     wallpaper).
 *   - The first picture is shown at once.
 *   - A later pick (resize, wallpaper change, scheme change) is preloaded and
 *     then swapped in; a resize that lands on the same picture does not reload.
 *   - Resize is debounced 250 ms; a wallpaper or scheme change re-picks at once.
 *   - A late load of an older choice never wins over a newer one.
 */
export function usePickedWallpaper(
  files: WallpaperFiles | undefined,
  scheme: WallpaperScheme,
): { url: string | undefined } {
  const pick = (): string | undefined => {
    if (!files) return undefined;
    const { width, height } = viewportDevicePixels();
    return pickWallpaperFile(files, width, height, scheme) ?? undefined;
  };

  // The last picture that finished loading, undefined while there is none.
  const [shown, setShown] = useState(pick);

  useEffect(() => {
    if (!files) {
      // Forget it, so a later wallpaper with files does not start with it.
      setShown(undefined);
      return;
    }
    // Coming from a wallpaper without files: this first picture is on screen
    // already, so it stays there while a next one loads.
    setShown((s) => s ?? pick());
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // The newest choice. A load that ends after another choice was made is
    // dropped, also when the choice went back to the picture on screen.
    let wanted: string | null | undefined = null;

    const apply = async () => {
      const next = pick();
      if (next === wanted) return;
      wanted = next;
      if (next) await preload(next);
      if (live && wanted === next) setShown(next);
    };

    void apply();
    const onResize = () => {
      clearTimeout(timer);
      timer = setTimeout(() => void apply(), 250);
    };
    window.addEventListener("resize", onResize);
    return () => {
      live = false;
      clearTimeout(timer);
      window.removeEventListener("resize", onResize);
    };
    // `pick` only reads `files` and `scheme`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [files, scheme]);

  // Worked out here, not copied into state during render: React can replay an
  // older setShown after such a copy and bring back the previous wallpaper.
  return { url: files ? (shown ?? pick()) : undefined };
}
