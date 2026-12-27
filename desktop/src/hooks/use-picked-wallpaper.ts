// Resolve the picture file of a wallpaper that fits the current viewport, the
// way the native desktop's `taos-wallpaper path` does. Wallpapers that ship
// per-size picture files (dark + light) pick the one that matches the screen
// (same orientation, nearest aspect, smallest large-enough, else largest) and
// re-pick when the viewport changes.
//
// The viewport is measured in device pixels (CSS size x devicePixelRatio) so a
// 390x844 phone at 3x asks for the portrait picture, and a 3440x1440 ultrawide
// asks for a landscape one. Wallpapers without per-size files (the single-image
// ones) return { url: undefined } and the caller falls back to its plain image.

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

/**
 * Return `{ url }`: the CSS url(...) of the wallpaper picture that fits the
 * current viewport, or `{ url: undefined }` when there is nothing to pick from
 * (no files, or an empty file map) so the caller uses its plain image.
 *
 * `files` is the active wallpaper's per-size picture maps and `scheme` the
 * active colour scheme; both come from the theme store at the call site. The
 * pick re-runs on resize, debounced so a drag-resize does not thrash the
 * picture, and only swaps the value when the picked file actually changes (so a
 * resize that lands on the same picture does not reload it). It also re-picks
 * immediately when `files` or `scheme` change, so switching wallpaper or theme
 * swaps the picture without waiting for the resize debounce.
 */
export function usePickedWallpaper(
  files: WallpaperFiles | undefined,
  scheme: WallpaperScheme,
): { url: string | undefined } {
  const [picked, setPicked] = useState<string | undefined>(() => {
    if (!files) return undefined;
    const { width, height } = viewportDevicePixels();
    return pickWallpaperFile(files, width, height, scheme) ?? undefined;
  });

  useEffect(() => {
    if (!files) {
      setPicked(undefined);
      return;
    }
    let timer: ReturnType<typeof setTimeout>;
    const repick = () => {
      const { width, height } = viewportDevicePixels();
      const next = pickWallpaperFile(files, width, height, scheme);
      setPicked((prev) => (prev === (next ?? undefined) ? prev : next ?? undefined));
    };
    const onResize = () => {
      clearTimeout(timer);
      timer = setTimeout(repick, 250);
    };
    repick();
    window.addEventListener("resize", onResize);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("resize", onResize);
    };
  }, [files, scheme]);

  return { url: picked };
}