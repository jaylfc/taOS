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

import { useEffect, useRef, useState } from "react";
import { pickWallpaperFile, type WallpaperFiles, type WallpaperScheme } from "@/stores/pick-wallpaper-file";

function viewportDevicePixels(): { width: number; height: number } {
  if (typeof window === "undefined") return { width: 1920, height: 1080 };
  const dpr = window.devicePixelRatio || 1;
  return {
    width: Math.round(window.innerWidth * dpr),
    height: Math.round(window.innerHeight * dpr),
  };
}

// Load a picture so the swap never flashes. Resolves true on success, false on
// error; the caller swaps anyway rather than stick on a broken image.
function preload(url: string): Promise<boolean> {
  return new Promise((resolve) => {
    if (typeof Image === "undefined") {
      resolve(true);
      return;
    }
    const img = new Image();
    const done = (ok: boolean) => resolve(ok);
    img.onload = () => {
      if (typeof img.decode === "function") {
        img.decode().then(() => done(true)).catch(() => done(true));
      } else {
        done(true);
      }
    };
    img.onerror = () => done(false);
    img.src = url;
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
  // The picture on screen. The first pick is computed synchronously in the
  // initializer so the first paint already has it.
  const [shown, setShown] = useState<string | undefined>(() => {
    if (!files) return undefined;
    const { width, height } = viewportDevicePixels();
    return pickWallpaperFile(files, width, height, scheme) ?? undefined;
  });

  // Monotonic token: a preload whose token is no longer current is discarded,
  // so a late load of an older choice never wins over a newer one.
  const tokenRef = useRef(0);

  // Adjust state during render (the React "derive state from props" pattern):
  // when `files` changes, remember it; when it becomes undefined, clear the
  // shown picture in the SAME render so no stale wallpaper survives a paint.
  const [lastFiles, setLastFiles] = useState(files);
  if (files !== lastFiles) {
    setLastFiles(files);
    if (!files) {
      tokenRef.current += 1;
      setShown(undefined);
    }
  }

  useEffect(() => {
    // No files: already cleared synchronously above; nothing to preload.
    if (!files) return;

    const token = ++tokenRef.current;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const apply = async () => {
      const { width, height } = viewportDevicePixels();
      const next = pickWallpaperFile(files, width, height, scheme) ?? undefined;
      if (next === shown) return; // same picture: no swap, no reload
      if (next === undefined) {
        if (tokenRef.current === token) setShown(undefined);
        return;
      }
      // Nothing on screen yet (first picture, or switching back from a
      // wallpaper without files): show it at once and warm the cache.
      if (shown === undefined) {
        if (tokenRef.current === token) setShown(next);
        void preload(next);
        return;
      }
      // Otherwise preload, then swap only if this is still the latest choice.
      await preload(next);
      if (tokenRef.current !== token) return; // a newer choice won
      const settled = pickWallpaperFile(files, viewportDevicePixels().width, viewportDevicePixels().height, scheme) ?? undefined;
      setShown(settled ?? undefined);
    };

    // A wallpaper or scheme change re-picks at once; a resize is debounced.
    void apply();
    const onResize = () => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        void apply();
      }, 250);
    };
    window.addEventListener("resize", onResize);
    return () => {
      if (timer) clearTimeout(timer);
      window.removeEventListener("resize", onResize);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [files, scheme]);

  return { url: shown };
}
