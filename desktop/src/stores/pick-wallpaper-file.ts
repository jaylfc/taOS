// Pick which picture file of a wallpaper fits a viewport, the same way the
// native desktop's `taos-wallpaper path` does: same orientation first, then the
// nearest aspect ratio, then the smallest picture that is large enough, else the
// largest. Pure and deterministic so it can be tested without a DOM.
//
// `files` maps a "WxH" size key to a CSS url(...) string, split by scheme
// (dark/light). `width`/`height` are the viewport in device pixels (the caller
// multiplies the CSS size by devicePixelRatio), so a 390x844 phone at 3x asks
// for 1170x2532 and gets the portrait picture.

export interface WallpaperFiles {
  dark: Record<string, string>;
  light: Record<string, string>;
}

export type WallpaperScheme = "dark" | "light";

interface Entry {
  size: string;
  w: number;
  h: number;
  url: string;
}

function parseSize(size: string): { w: number; h: number } | null {
  const m = size.match(/^(\d+)x(\d+)$/);
  if (!m) return null;
  return { w: Number(m[1]), h: Number(m[2]) };
}

function entriesOf(map: Record<string, string>): Entry[] {
  const out: Entry[] = [];
  for (const [size, url] of Object.entries(map)) {
    const dim = parseSize(size);
    if (!dim) continue;
    out.push({ size, w: dim.w, h: dim.h, url });
  }
  return out;
}

/**
 * Return the CSS url(...) of the picture that best fits `width` x `height`
 * device pixels, or null when there is nothing to pick from.
 *
 * Order (matching `taos-wallpaper path`):
 *   1. same orientation as the target (landscape target -> landscape pictures,
 *      portrait target -> portrait pictures);
 *   2. then the smallest picture that is at least as large as the target in both
 *      dimensions, nearest aspect ratio first among equals (so a 1080p screen
 *      does not pull a 5K picture);
 *   3. if none is large enough, the largest picture available, nearest aspect
 *      ratio first.
 */
export function pickWallpaperFile(
  files: WallpaperFiles | undefined | null,
  width: number,
  height: number,
  scheme: WallpaperScheme = "dark",
): string | null {
  if (!files) return null;
  const map = scheme === "light" ? files.light : files.dark;
  const all = entriesOf(map);
  if (all.length === 0) return null;

  const targetLandscape = width >= height;
  // 1. same orientation first (fall back to the whole set if orientation is absent)
  const oriented = all.filter((e) => (e.w >= e.h) === targetLandscape);
  const pool = oriented.length > 0 ? oriented : all;

  const targetAspect = width / height;
  // Nearest aspect ratio first, then smaller pixel count: used as the tie-break
  // within each branch below so equal-aspect pictures resolve deterministically.
  const byAspect = (a: Entry, b: Entry) => {
    const da = Math.abs(a.w / a.h - targetAspect);
    const db = Math.abs(b.w / b.h - targetAspect);
    if (da !== db) return da - db;
    return a.w * a.h - b.w * b.h;
  };

  // 2. smallest picture large enough in both dimensions
  const bigEnough = pool.filter((e) => e.w >= width && e.h >= height);
  if (bigEnough.length > 0) {
    bigEnough.sort((a, b) => a.w * a.h - b.w * b.h || byAspect(a, b));
    return bigEnough[0]!.url;
  }

  // 3. none large enough: the largest available, nearest aspect first
  const sorted = [...pool].sort((a, b) => b.w * b.h - a.w * a.h || byAspect(a, b));
  return sorted[0]!.url;
}